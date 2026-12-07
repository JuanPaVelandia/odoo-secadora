from odoo import api, fields, models, _
from odoo.exceptions import UserError

# Margen al comparar porcentajes: el reparto se escribe en pesos y el
# porcentaje sale de una división, así que nunca cierra exacto.
TOLERANCIA_PORCENTAJE = 0.01


class MaintenanceInvoiceSplitWizard(models.TransientModel):
    """Repartir el costo de una factura entre varios equipos.

    Reemplaza las dos tablas de la pestaña Mantenimiento (porcentajes a mano
    por factura y filas repetidas por línea) por una sola pregunta: a qué
    equipos y cuánto a cada uno. El reparto se aplica igual a todas las líneas
    de mantenimiento de la factura.
    """

    _name = 'maintenance.invoice.split.wizard'
    _description = 'Repartir factura entre equipos'

    move_id = fields.Many2one('account.move', string='Factura', required=True)
    move_name = fields.Char(related='move_id.name', string='Número')
    partner_id = fields.Many2one(related='move_id.partner_id', string='Proveedor')
    x_whatsapp_mensaje = fields.Char(related='move_id.x_whatsapp_mensaje')
    currency_id = fields.Many2one(related='move_id.currency_id')
    amount_total = fields.Monetary(
        string='Total a repartir',
        compute='_compute_amount_total',
        currency_field='currency_id',
    )
    modo = fields.Selection(
        selection=[
            ('iguales', 'Partes iguales'),
            ('monto', 'Por monto'),
            ('porcentaje', 'Por porcentaje'),
        ],
        string='Cómo repartir',
        default='iguales',
        required=True,
    )
    request_id = fields.Many2one(
        'maintenance.request',
        string='Orden de trabajo',
        help='Aplica a todos los equipos del reparto, salvo a los que se les '
             'indique una orden propia en su fila.',
    )
    line_ids = fields.One2many(
        'maintenance.invoice.split.wizard.line',
        'wizard_id',
        string='Equipos',
    )
    amount_remaining = fields.Monetary(
        string='Falta por repartir',
        compute='_compute_saldo',
        currency_field='currency_id',
    )
    amount_excess = fields.Monetary(
        string='Sobra',
        compute='_compute_saldo',
        currency_field='currency_id',
    )
    percentage_remaining = fields.Float(compute='_compute_saldo')
    completo = fields.Boolean(compute='_compute_saldo')
    detalle_distinto = fields.Boolean(
        help='Las líneas de la factura tenían repartos distintos entre sí.',
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        move = self.env['account.move'].browse(res.get('move_id'))
        if move:
            res.update(self._reparto_actual(move))
        return res

    @api.model
    def _reparto_actual(self, move):
        """Cómo está repartida hoy la factura, para abrir el modal con eso."""
        CostLine = self.env['maintenance.equipment.cost.line'].sudo()
        costos = CostLine.search([
            ('move_id', '=', move.id),
            ('equipment_id', '!=', False),
        ])
        lineas_factura = move._lineas_reparto_mantenimiento()
        total = sum(lineas_factura.mapped('price_total'))
        filas = []
        detalle_distinto = False
        if costos:
            # Lo que manda es el costo real, no la tabla de la factura: el
            # detalle por línea puede haberse editado después.
            for equipo in costos.equipment_id:
                suyos = costos.filtered(lambda c: c.equipment_id == equipo)
                monto = sum(suyos.mapped('amount'))
                porcentaje = monto * 100.0 / total if total else 0.0
                filas.append({
                    'equipment_id': equipo.id,
                    'amount': monto,
                    'percentage': porcentaje,
                    'request_id': suyos.request_id.id
                    if len(suyos.request_id) == 1 else False,
                })
                for ml in lineas_factura:
                    en_linea = sum(suyos.filtered(
                        lambda c: c.move_line_id == ml).mapped('percentage'))
                    if abs(en_linea - porcentaje) > TOLERANCIA_PORCENTAJE:
                        detalle_distinto = True
        else:
            # Factura en borrador: todavía no hay costos, solo la intención.
            for fila in move.sudo().maintenance_equipment_line_ids.filtered(
                    'equipment_id'):
                filas.append({
                    'equipment_id': fila.equipment_id.id,
                    'amount': total * fila.percentage / 100.0,
                    'percentage': fila.percentage,
                    'request_id': fila.request_id.id,
                })

        ots = {f['request_id'] for f in filas}
        if not filas:
            ot_comun = move.maintenance_request_id.id
        elif len(ots) == 1:
            # Una misma OT en todos: se muestra una vez arriba, no por fila.
            ot_comun = ots.pop()
            for f in filas:
                f['request_id'] = False
        else:
            ot_comun = False

        porcentajes = [f['percentage'] for f in filas]
        parejo = not filas or (
            max(porcentajes) - min(porcentajes) <= TOLERANCIA_PORCENTAJE
            and abs(sum(porcentajes) - 100.0) <= TOLERANCIA_PORCENTAJE)
        return {
            'modo': 'iguales' if parejo else 'monto',
            'request_id': ot_comun,
            'detalle_distinto': detalle_distinto,
            'line_ids': [(0, 0, f) for f in filas],
        }

    @api.depends('move_id')
    def _compute_amount_total(self):
        for wiz in self:
            wiz.amount_total = sum(
                wiz.move_id._lineas_reparto_mantenimiento().mapped('price_total')
            ) if wiz.move_id else 0.0

    @api.depends('line_ids.amount', 'line_ids.percentage', 'amount_total', 'modo')
    def _compute_saldo(self):
        for wiz in self:
            moneda = wiz.currency_id
            repartido = sum(wiz.line_ids.mapped('amount'))
            saldo = wiz.amount_total - repartido
            if moneda:
                saldo = moneda.round(saldo)
            wiz.amount_remaining = max(saldo, 0.0)
            wiz.amount_excess = max(-saldo, 0.0)
            wiz.percentage_remaining = max(
                100.0 - sum(wiz.line_ids.mapped('percentage')), 0.0)
            wiz.completo = bool(wiz.line_ids) and not saldo

    @api.onchange('modo', 'line_ids')
    def _onchange_reparto(self):
        self._recalcular_reparto()

    def _recalcular_reparto(self):
        """Mantener monto y porcentaje de cada fila de acuerdo entre sí.

        Según el modo, uno de los dos lo escribe la persona y el otro se
        deduce; en partes iguales se deducen ambos.
        """
        self.ensure_one()
        lineas = self.line_ids
        total = self.amount_total
        if not lineas:
            return
        moneda = self.currency_id
        redondear = moneda.round if moneda else (lambda v: round(v, 2))
        if self.modo == 'iguales':
            n = len(lineas)
            parte = redondear(total / n)
            for linea in lineas[:-1]:
                linea.amount = parte
                linea.percentage = 100.0 / n
            # La última se lleva el redondeo, para que cierre exacto.
            lineas[-1].amount = total - parte * (n - 1)
            lineas[-1].percentage = 100.0 - (100.0 / n) * (n - 1)
        elif self.modo == 'monto':
            for linea in lineas:
                linea.percentage = linea.amount * 100.0 / total if total else 0.0
        else:
            for linea in lineas:
                linea.amount = redondear(total * linea.percentage / 100.0)
            if abs(sum(lineas.mapped('percentage')) - 100.0) <= TOLERANCIA_PORCENTAJE:
                lineas[-1].amount = total - sum(lineas[:-1].mapped('amount'))

    def _porcentajes_finales(self):
        """Porcentaje de cada fila, validado y cerrado a 100 exacto."""
        self.ensure_one()
        lineas = self.line_ids
        moneda = self.currency_id
        if self.modo == 'porcentaje' or not self.amount_total:
            diferencia = 100.0 - sum(lineas.mapped('percentage'))
            if abs(diferencia) > TOLERANCIA_PORCENTAJE:
                raise UserError(_(
                    'Los porcentajes suman %(suma).2f%%; deben sumar 100%%.',
                    suma=100.0 - diferencia))
        else:
            diferencia = moneda.round(
                self.amount_total - sum(lineas.mapped('amount')))
            if diferencia > 0:
                raise UserError(_(
                    'Falta por repartir %(monto)s. Súmelo a un equipo o '
                    'agregue otro.',
                    monto=moneda.format(diferencia)))
            if diferencia < 0:
                raise UserError(_(
                    'El reparto se pasa del total de la factura por %(monto)s.',
                    monto=moneda.format(-diferencia)))
        porcentajes = lineas[:-1].mapped('percentage')
        return porcentajes + [max(100.0 - sum(porcentajes), 0.0)]

    def action_aplicar(self):
        self.ensure_one()
        lineas = self.line_ids
        if lineas.filtered(lambda l: not l.equipment_id):
            raise UserError(_('Hay una fila sin equipo: elíjalo o borre la fila.'))
        if len(lineas.equipment_id) != len(lineas):
            raise UserError(_(
                'Un equipo está repetido. Deje una sola fila por equipo.'))
        self._recalcular_reparto()
        reparto = []
        if lineas:
            reparto = [
                (linea.equipment_id.id, porcentaje,
                 (linea.request_id or self.request_id).id)
                for linea, porcentaje in zip(lineas, self._porcentajes_finales())
            ]
        self.move_id._aplicar_reparto_mantenimiento(
            reparto, request_id=self.request_id.id)
        return {'type': 'ir.actions.act_window_close'}


class MaintenanceInvoiceSplitWizardLine(models.TransientModel):
    _name = 'maintenance.invoice.split.wizard.line'
    _description = 'Equipo del reparto de una factura'

    wizard_id = fields.Many2one(
        'maintenance.invoice.split.wizard',
        required=True,
        ondelete='cascade',
    )
    equipment_id = fields.Many2one('maintenance.equipment', string='Equipo')
    request_id = fields.Many2one(
        'maintenance.request',
        string='Orden de trabajo',
        help='Solo si este equipo va a una orden distinta de la general.',
    )
    percentage = fields.Float(string='%')
    amount = fields.Monetary(string='Monto', currency_field='currency_id')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
