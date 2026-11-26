# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AccountLoan(models.Model):
    _inherit = 'account.loan'

    tipo_deuda_id = fields.Many2one(
        'secadora.deuda.tipo', string='Tipo de deuda',
        tracking=True, ondelete='restrict', index=True,
    )
    es_leasing = fields.Boolean(related='tipo_deuda_id.es_leasing')
    acreedor_id = fields.Many2one(
        'res.partner', string='Acreedor', tracking=True, index=True,
        help='Banco, entidad o persona a quien se le debe.',
    )
    numero_obligacion = fields.Char('N.º de obligación', tracking=True)
    tasa_tipo = fields.Selection(
        [('fija', 'Fija'), ('variable', 'Variable')],
        string='Tipo de tasa',
    )
    tasa_interes = fields.Float(
        'Tasa E.A. (%)', digits=(6, 2), tracking=True,
        help='Tasa efectiva anual. En tasa variable, la vigente hoy.',
    )
    tasa_referencia = fields.Char(
        'Referencia de la tasa',
        help='Cómo está pactada, por ejemplo "IBR + 4,5" o "DTF + 6".',
    )
    garantia = fields.Char('Garantía')
    equipo_ids = fields.Many2many(
        'maintenance.equipment', 'secadora_deuda_equipo_rel',
        'loan_id', 'equipo_id', string='Equipos en leasing',
    )
    opcion_compra = fields.Monetary('Opción de compra')
    linea_credito = fields.Char(
        'Línea de crédito',
        help='Nombre que le da el banco, por ejemplo "Finagro recursos '
             'propios" o "Agrofácil IBR".',
    )
    notas = fields.Text('Notas')

    # Control de la deuda sin depender de los asientos: el saldo sale de las
    # cuotas que no se han marcado como pagadas.
    saldo_capital = fields.Monetary(
        'Saldo de capital', compute='_compute_saldos', store=True,
        help='Capital de las cuotas que faltan por pagar.',
    )
    interes_pendiente = fields.Monetary(
        'Intereses por pagar', compute='_compute_saldos', store=True,
    )
    proxima_cuota_fecha = fields.Date(
        'Próxima cuota', compute='_compute_saldos', store=True,
    )
    proxima_cuota_valor = fields.Monetary(
        'Valor próxima cuota', compute='_compute_saldos', store=True,
    )
    plan_incompleto = fields.Boolean(
        'Plan de pagos incompleto', tracking=True,
        help='Falta el plan de pagos del banco: las cuotas cargadas no '
             'cubren toda la deuda o son estimadas.',
    )
    saldo_banco = fields.Monetary(
        'Saldo según el banco',
        help='Saldo de capital del último extracto o certificado.',
    )
    saldo_banco_fecha = fields.Date('Fecha del saldo del banco')

    @api.depends('line_ids.principal', 'line_ids.interest', 'line_ids.otros',
                 'line_ids.pagada', 'line_ids.date', 'line_ids.total_cuota')
    def _compute_saldos(self):
        for loan in self:
            pendientes = loan.line_ids.filtered(lambda l: not l.pagada).sorted('date')
            loan.saldo_capital = sum(pendientes.mapped('principal'))
            loan.interes_pendiente = sum(pendientes.mapped('interest'))
            loan.proxima_cuota_fecha = pendientes[:1].date
            loan.proxima_cuota_valor = pendientes[:1].total_cuota

    @api.onchange('tipo_deuda_id')
    def _onchange_tipo_deuda_id(self):
        if not self.es_leasing:
            self.equipo_ids = False
            self.opcion_compra = 0.0


class AccountLoanLine(models.Model):
    _inherit = 'account.loan.line'

    # Guardados para poder agrupar y filtrar las cuotas (flujo de pagos).
    company_id = fields.Many2one(store=True, index=True)
    acreedor_id = fields.Many2one(
        related='loan_id.acreedor_id', store=True, index=True)
    tipo_deuda_id = fields.Many2one(
        related='loan_id.tipo_deuda_id', store=True, index=True)
    pagada = fields.Boolean('Pagada', index=True)
    otros = fields.Monetary(
        'Seguros y otros',
        help='Seguros, comisiones y demás cargos que se pagan con la cuota.',
    )
    total_cuota = fields.Monetary(
        'Total a pagar', compute='_compute_total_cuota', store=True)
    estimada = fields.Boolean(
        'Estimada',
        help='El interés (o toda la cuota) es un cálculo propio y no un '
             'dato del banco, por ejemplo en tasa variable.',
    )
    nota = fields.Char('Nota')
    vencida = fields.Boolean(
        'Vencida', compute='_compute_vencida', search='_search_vencida')

    @api.depends('principal', 'interest', 'otros')
    def _compute_total_cuota(self):
        for line in self:
            line.total_cuota = line.principal + line.interest + line.otros

    @api.depends('pagada', 'date')
    def _compute_vencida(self):
        hoy = fields.Date.context_today(self)
        for line in self:
            line.vencida = bool(not line.pagada and line.date and line.date < hoy)

    def _search_vencida(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise NotImplementedError
        hoy = fields.Date.context_today(self)
        vencidas = [('pagada', '=', False), ('date', '<', hoy)]
        if (operator == '=') == value:
            return vencidas
        return ['|', ('pagada', '=', True), ('date', '>=', hoy)]
