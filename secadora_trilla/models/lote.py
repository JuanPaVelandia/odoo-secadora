# -*- coding: utf-8 -*-

from markupsafe import Markup, escape

from odoo import models, fields, api
from odoo.exceptions import UserError


def _fmt(valor, decimales=0):
    """Número con separador de miles colombiano (1.234.567)."""
    texto = f'{valor:,.{decimales}f}'
    return texto.replace(',', '#').replace('.', ',').replace('#', '.')


class TrillaLote(models.Model):
    """Un lote de seco enviado a trillar a Fedearroz y su liquidación."""
    _name = 'secadora.trilla.lote'
    _description = 'Lote de trilla'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'fecha desc, id desc'

    name = fields.Char(
        string='Número', required=True, copy=False, readonly=True,
        index=True, default=lambda self: 'Nuevo')
    fecha = fields.Date(
        string='Fecha de trilla', required=True,
        default=fields.Date.context_today, tracking=True)
    state = fields.Selection([
        ('en_trilla', 'En trilla'),
        ('liquidado', 'Liquidado'),
        ('cerrado', 'Cerrado'),
    ], string='Estado', default='en_trilla', required=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Dueño del arroz', required=True, index=True,
        tracking=True,
        help='Empresa (agricultor) dueña del arroz. Las facturas y el '
             'inventario del lote quedan en esta empresa.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    trilladora_id = fields.Many2one(
        'res.partner', string='Trilladora', tracking=True,
        compute='_compute_trilladora_id', store=True, readonly=False,
        help='Proveedor que factura la trilla; sale de la maquila.')
    dueno_id = fields.Many2one(
        related='company_id.partner_id', store=True, string='Contacto del dueño')
    cosecha_id = fields.Many2one(
        'account.analytic.account', string='Cosecha', tracking=True,
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha())
    variedad_id = fields.Many2one('secadora.variedad.arroz', string='Variedad')

    # --- Maquila ---
    lugar_trilla_id = fields.Many2one(
        'secadora.lugar', string='Maquila', required=True, tracking=True,
        domain=[('es_trilladora', '=', True)],
        default=lambda self: self.env['secadora.lugar'].search([('es_trilladora', '=', True)], limit=1),
        help='Molino que trilló. El seco sale del que el dueño tiene allá y el '
             'producto queda en su bodega.')
    consumo_ids = fields.One2many(
        'secadora.trilla.consumo', 'lote_id', string='Seco consumido (PEPS)', readonly=True)
    flete_count = fields.Integer(compute='_compute_flete_count')
    total_fletes = fields.Monetary(
        string='Fletes del seco', compute='_compute_flete_count',
        help='Parte de los fletes de los envíos que consume esta trilla (PEPS).')
    kg_seco_sin_envio = fields.Float(
        string='Seco sin envío registrado', compute='_compute_flete_count', digits=(12, 0),
        help='Kg trillados que no cubre ningún envío registrado a la maquila: '
             'faltan pesajes de "Servicio de trilla".')
    notas = fields.Text(string='Notas')

    resultado_ids = fields.One2many('secadora.trilla.resultado', 'lote_id', string='Resultado de trilla')
    asignacion_ids = fields.One2many(
        'secadora.trilla.asignacion', 'lote_id', string='Ventas (PEPS)', readonly=True,
        help='Parte de cada venta que sale de esta trilla, repartida por PEPS.')
    costo_ids = fields.One2many('secadora.trilla.costo', 'lote_id', string='Costos')

    # --- Seco ---
    kg_seco = fields.Float(
        string='Kg de seco trillado', digits=(12, 0), tracking=True,
        help='Kilos de seco que la maquila reporta como trillados en este lote. '
             'Salen del seco que el dueño tiene en la maquila (PEPS).')

    # --- Resultado ---
    kg_resultado = fields.Float(
        string='Kg en subproductos', compute='_compute_totales', store=True, digits=(12, 0))
    diferencia_resultado = fields.Float(
        string='Seco sin repartir', compute='_compute_totales', store=True, digits=(12, 0),
        help='Kg de seco menos la suma de los subproductos. Debe quedar en cero.')
    valor_bruto = fields.Monetary(
        string='Valor de subproductos', compute='_compute_totales', store=True)
    total_costos = fields.Monetary(string='Total costos', compute='_compute_totales', store=True)
    total_neto = fields.Monetary(string='Total neto', compute='_compute_totales', store=True)
    precio_seco = fields.Float(
        string='Precio del seco ($/kg)', compute='_compute_totales', store=True,
        digits=(12, 2), help='Total neto dividido entre los kg de seco.')

    # --- Rendimientos (fracciones; se muestran como %) ---
    pct_rp = fields.Float(string='%RP', compute='_compute_totales', store=True, digits=(12, 6))
    pct_gp = fields.Float(string='%GP', compute='_compute_totales', store=True, digits=(12, 6))
    pct_partido = fields.Float(
        string='%Partido (seco)', compute='_compute_totales', store=True, digits=(12, 6))
    pct_ip = fields.Float(string='%IP', compute='_compute_totales', store=True, digits=(12, 6))

    # --- Negociación por bulto ---
    pct_partido_negociado = fields.Float(
        string='% de partido negociado', default=0.11, digits=(12, 4))
    precio_bulto_negociado = fields.Float(string='Precio por bulto', digits=(12, 0))
    bultos_equivalentes = fields.Float(
        string='Bultos de 50 kg equivalentes', compute='_compute_totales',
        store=True, digits=(12, 0),
        help='Kg de excelso / ((1 − % de partido) × 50).')
    kg_partido_clasificado = fields.Float(
        string='Cristal clasificado total', compute='_compute_totales',
        store=True, digits=(12, 0), help='%Partido (seco) × kg de seco.')

    # --- Ventas (PEPS) ---
    total_ventas = fields.Monetary(
        string='Ventas asignadas', compute='_compute_ventas', store=True)
    kg_vendidos = fields.Float(
        string='Kg vendidos', compute='_compute_ventas', store=True, digits=(12, 0))
    kg_por_vender = fields.Float(
        string='Kg por vender', compute='_compute_ventas', store=True, digits=(12, 0),
        help='Producción del lote que todavía no ha consumido ninguna venta.')
    stock_move_ids = fields.One2many('stock.move', 'trilla_lote_id', string='Movimientos de inventario')
    factura_ids = fields.Many2many(
        'account.move', string='Facturas', compute='_compute_facturas')
    factura_count = fields.Integer(compute='_compute_facturas')
    saldo_html = fields.Html(
        string='Saldos por producto', compute='_compute_saldo_html', sanitize=False)

    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'secadora.trilla.lote') or 'Nuevo'
        lotes = super().create(vals_list)
        self.env['secadora.trilla.consumo']._recalcular(lotes._claves_seco())
        for lote in lotes:
            if not lote.resultado_ids:
                lote._cargar_subproductos()
            if not lote.costo_ids:
                lote._cargar_costos_estandar()
        return lotes

    @api.depends('kg_seco', 'pct_partido_negociado',
                 'resultado_ids.kg', 'resultado_ids.valor',
                 'resultado_ids.subproducto_id', 'costo_ids.valor')
    def _compute_totales(self):
        for rec in self:
            res = rec.resultado_ids
            seco = rec.kg_seco
            kg_rp = sum(res.filtered(lambda r: r.subproducto_id.en_rp).mapped('kg'))
            kg_gp = sum(res.filtered(lambda r: r.subproducto_id.en_gp).mapped('kg'))
            kg_ip = sum(res.filtered(lambda r: r.subproducto_id.en_ip).mapped('kg'))
            kg_part = sum(res.filtered(lambda r: r.subproducto_id.en_partido_seco).mapped('kg'))
            excelso = rec._kg_excelso()

            rec.kg_resultado = sum(res.mapped('kg'))
            rec.diferencia_resultado = seco - rec.kg_resultado
            rec.valor_bruto = sum(res.mapped('valor'))
            rec.total_costos = sum(rec.costo_ids.mapped('valor'))
            rec.total_neto = rec.valor_bruto - rec.total_costos
            rec.precio_seco = rec.total_neto / seco if seco else 0.0
            rec.pct_rp = kg_rp / seco if seco else 0.0
            rec.pct_gp = kg_gp / kg_rp if kg_rp else 0.0
            rec.pct_partido = kg_part / seco if seco else 0.0
            rec.pct_ip = kg_ip / seco if seco else 0.0
            divisor = (1 - rec.pct_partido_negociado) * 50
            rec.bultos_equivalentes = excelso / divisor if divisor else 0.0
            rec.kg_partido_clasificado = rec.pct_partido * seco

    def _kg_excelso(self):
        """Kg del subproducto Excelso (base de los bultos equivalentes)."""
        self.ensure_one()
        excelso = self.env.ref('secadora_trilla.subproducto_excelso', raise_if_not_found=False)
        lineas = self.resultado_ids.filtered(lambda r: r.subproducto_id == excelso)
        return sum(lineas.mapped('kg'))

    @api.depends('asignacion_ids.valor', 'asignacion_ids.kg', 'resultado_ids.kg', 'state')
    def _compute_ventas(self):
        for rec in self:
            rec.total_ventas = sum(rec.asignacion_ids.mapped('valor'))
            rec.kg_vendidos = sum(rec.asignacion_ids.mapped('kg'))
            producido = sum(rec.resultado_ids.filtered(
                lambda r: r.subproducto_id.producto_venta_id.product_id).mapped('kg')) \
                if rec._inventario_activo() else 0.0
            rec.kg_por_vender = max(producido - rec.kg_vendidos, 0.0)

    # --- Promedios de venta por producto (de lo asignado por PEPS) -----

    def _ventas_de(self, productos):
        self.ensure_one()
        return self.asignacion_ids.filtered(lambda a: a.producto_id in productos)

    def _promedio_ventas(self, productos, campo):
        """Promedio ponderado por kg de un campo de las ventas asignadas ($/kg)."""
        ventas = self._ventas_de(productos)
        kg = sum(ventas.mapped('kg'))
        if not kg:
            return None
        return sum(ventas.mapped(campo)) / kg

    @api.depends('resultado_ids.kg', 'asignacion_ids.kg', 'asignacion_ids.valor',
                 'asignacion_ids.flete', 'asignacion_ids.producto_id')
    def _compute_saldo_html(self):
        for rec in self:
            productos = rec.resultado_ids.mapped('subproducto_id.producto_venta_id') \
                | rec.asignacion_ids.mapped('producto_id')
            productos = productos.sorted(lambda p: (p.sequence, p.id))
            filas = []
            for prod in productos:
                producido = sum(rec.resultado_ids.filtered(
                    lambda r: r.subproducto_id.producto_venta_id == prod).mapped('kg'))
                ventas = rec._ventas_de(prod)
                vendido = sum(ventas.mapped('kg'))
                saldo = producido - vendido
                precio = rec._promedio_ventas(prod, 'valor')
                flete = rec._promedio_ventas(prod, 'flete')
                bultos = (saldo / prod.peso_empaque) if prod.peso_empaque else None
                estilo_saldo = ' class="text-danger fw-bold"' if saldo < -0.5 else ''
                filas.append(Markup(
                    '<tr><td>{}</td><td style="text-align:right">{}</td><td style="text-align:right">{}</td>'
                    '<td style="text-align:right"{}>{}</td><td style="text-align:right">{}</td>'
                    '<td style="text-align:right">{}</td><td style="text-align:right">{}</td></tr>'
                ).format(
                    escape(prod.name), _fmt(producido), _fmt(vendido),
                    Markup(estilo_saldo), _fmt(saldo),
                    _fmt(bultos) if bultos is not None else '—',
                    _fmt(precio, 2) if precio is not None
                    else Markup('<i>{}</i>').format(_fmt(prod.precio_referencia, 2) + ' ref.'),
                    _fmt(flete, 2) if flete is not None else '—',
                ))
            rec.saldo_html = Markup(
                '<table class="table table-sm o_trilla_saldos"><thead><tr>'
                '<th>Producto</th><th style="text-align:right">Producido (kg)</th>'
                '<th style="text-align:right">Vendido PEPS (kg)</th><th style="text-align:right">Por vender (kg)</th>'
                '<th style="text-align:right">Por vender (bultos)</th><th style="text-align:right">Precio prom. $/kg</th>'
                '<th style="text-align:right">Flete prom. $/kg</th></tr></thead><tbody>{}</tbody></table>'
            ).format(Markup('').join(filas))

    @api.depends('lugar_trilla_id')
    def _compute_trilladora_id(self):
        for rec in self:
            if rec.lugar_trilla_id.trilladora_partner_id:
                rec.trilladora_id = rec.lugar_trilla_id.trilladora_partner_id

    def _fletes_seco(self):
        self.ensure_one()
        return self.sudo().consumo_ids.mapped('pesaje_id.flete_ids').filtered(
            lambda f: f.state != 'cancelado')

    @api.depends('consumo_ids.flete', 'consumo_ids.kg', 'consumo_ids.pesaje_id')
    def _compute_flete_count(self):
        for rec in self:
            rec.flete_count = len(rec._fletes_seco())
            rec.total_fletes = sum(rec.consumo_ids.mapped('flete'))
            rec.kg_seco_sin_envio = sum(rec.consumo_ids.filtered(lambda c: not c.pesaje_id).mapped('kg'))

    def action_ver_fletes(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Fletes del seco',
            'res_model': 'secadora.flete',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self._fletes_seco().ids)],
        }

    @api.depends('asignacion_ids.venta_id.factura_id')
    def _compute_facturas(self):
        for rec in self:
            rec.factura_ids = rec.asignacion_ids.mapped('venta_id.factura_id')
            rec.factura_count = len(rec.factura_ids)

    # --- Inventario ----------------------------------------------------

    def _inventario_activo(self):
        self.ensure_one()
        return self.state in ('liquidado', 'cerrado')

    def _sincronizar_inventario(self):
        """Entrada al inventario del dueño de cada subproducto trillado.
        Las ventas salen de ese inventario por su cuenta."""
        Move = self.env['stock.move']
        for rec in self:
            if not rec._inventario_activo():
                continue
            # Un movimiento por producto de venta, en bultos: excelso y
            # partido entran juntos como blanco (bultos de la suma).
            for prod in rec.resultado_ids.mapped('subproducto_id.producto_venta_id'):
                lineas = rec.resultado_ids.filtered(
                    lambda r: r.subproducto_id.producto_venta_id == prod)
                moves = lineas.mapped('stock_move_id')
                (moves[1:])._trilla_anular()
                move = Move._trilla_sincronizar(
                    moves[:1], rec.company_id, rec.lugar_trilla_id, prod.product_id,
                    prod._cantidad_inventario(sum(lineas.mapped('kg'))), True, rec.fecha,
                    '%s %s' % (rec.name, prod.name), lote=rec)
                lineas.write({'stock_move_id': move.id})
            # Movimientos de líneas que ya no existen o cambiaron de producto.
            sobran = rec.stock_move_ids - rec.resultado_ids.mapped('stock_move_id')
            sobran._trilla_anular()

    def _anular_inventario(self):
        for rec in self:
            rec.stock_move_ids._trilla_anular()
            rec.resultado_ids.write({'stock_move_id': False})

    def _recalcular_peps(self, companies=None):
        companies = (companies or self.env['res.company']) | self.mapped('company_id')
        self.flush_model()
        self.env['secadora.trilla.resultado'].flush_model()
        self.env['secadora.trilla.asignacion']._recalcular(companies)

    def _claves_seco(self):
        return {(l.company_id.id, l.lugar_trilla_id.id) for l in self}

    def write(self, vals):
        cambia_peps = {'company_id', 'fecha', 'state', 'lugar_trilla_id'} & set(vals)
        cambia_seco = {'company_id', 'fecha', 'kg_seco', 'lugar_trilla_id'} & set(vals)
        antes = self.mapped('company_id') if cambia_peps else None
        claves = self._claves_seco() if cambia_seco else None
        if 'lugar_trilla_id' in vals or 'company_id' in vals:
            # El producto ya entrado queda en otra bodega: se rehace al liquidar.
            self.filtered(lambda l: l._inventario_activo())._anular_inventario()
        res = super().write(vals)
        if 'lugar_trilla_id' in vals or 'company_id' in vals:
            self._sincronizar_inventario()
        if claves is not None:
            self.env['secadora.trilla.consumo']._recalcular(claves | self._claves_seco())
        if antes is not None:
            self._recalcular_peps(antes)
        return res

    def unlink(self):
        companies = self.mapped('company_id')
        claves = self._claves_seco()
        self._anular_inventario()
        res = super().unlink()
        self.env['secadora.trilla.asignacion']._recalcular(companies)
        self.env['secadora.trilla.consumo']._recalcular(claves)
        return res

    # --- Acciones ------------------------------------------------------

    def _cargar_subproductos(self):
        for rec in self:
            existentes = rec.resultado_ids.mapped('subproducto_id')
            nuevos = self.env['secadora.trilla.subproducto'].search([]) - existentes
            self.env['secadora.trilla.resultado'].create([
                {'lote_id': rec.id, 'subproducto_id': s.id} for s in nuevos])

    def _cargar_costos_estandar(self):
        for rec in self:
            existentes = set(rec.costo_ids.mapped('name'))
            vals = []
            for p in self.env['secadora.trilla.costo.plantilla'].search([]):
                if p.name in existentes:
                    continue
                vals.append({
                    'lote_id': rec.id,
                    'name': p.name,
                    'sequence': p.sequence,
                    'base_tipo': p.base_tipo,
                    'subproducto_ids': [(6, 0, p.subproducto_ids.ids)],
                    'tarifa_origen': p.tarifa_origen,
                    'tarifa_manual': p.tarifa_manual,
                    'porcentaje': p.porcentaje,
                })
            self.env['secadora.trilla.costo'].create(vals)

    def action_cargar_subproductos(self):
        self._cargar_subproductos()

    def action_cargar_costos_estandar(self):
        self._cargar_costos_estandar()

    def action_liquidar(self):
        for rec in self:
            if not rec.kg_seco:
                raise UserError('Registre los kg de seco antes de liquidar.')
            if abs(rec.diferencia_resultado) > 1:
                raise UserError(
                    'Los subproductos suman %s kg y el seco es %s kg. Corrija la '
                    'diferencia antes de liquidar.' % (_fmt(rec.kg_resultado), _fmt(rec.kg_seco)))
        self.write({'state': 'liquidado'})
        self._sincronizar_inventario()

    def action_cerrar(self):
        self.write({'state': 'cerrado'})

    def action_reabrir(self):
        """Vuelve a trilla: el inventario del lote se deja en cero y se
        rehace al liquidar de nuevo."""
        self._anular_inventario()
        self.write({'state': 'en_trilla'})

    def action_ver_facturas(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Facturas',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.factura_ids.ids)],
        }

    def action_ver_inventario(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Movimientos de inventario',
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('trilla_lote_id', '=', self.id)],
        }
