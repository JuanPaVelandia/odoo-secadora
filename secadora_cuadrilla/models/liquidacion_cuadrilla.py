# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class LiquidacionCuadrilla(models.Model):
    _name = 'secadora.cuadrilla.liquidacion'
    _description = 'Liquidación de Cuadrilla'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name desc'

    name = fields.Char(
        string='Número',
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: 'Nuevo',
    )
    fecha = fields.Date(
        string='Fecha',
        required=True,
        default=fields.Date.context_today,
        tracking=True,
    )
    fecha_desde = fields.Date(
        string='Fecha Desde',
        required=True,
        tracking=True,
    )
    fecha_hasta = fields.Date(
        string='Fecha Hasta',
        required=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    linea_ids = fields.One2many(
        'secadora.cuadrilla.liquidacion.linea',
        'liquidacion_id',
        string='Líneas de Servicio',
    )
    deduccion_ids = fields.One2many(
        'secadora.cuadrilla.liquidacion.deduccion',
        'liquidacion_id',
        string='Deducciones',
    )
    total_servicios = fields.Float(
        string='Total Servicios ($)',
        compute='_compute_totales',
        store=True,
        digits=(12, 2),
    )
    total_deducciones = fields.Float(
        string='Total Deducciones ($)',
        compute='_compute_totales',
        store=True,
        digits=(12, 2),
    )
    total_neto = fields.Float(
        string='Total Neto ($)',
        compute='_compute_totales',
        store=True,
        digits=(12, 2),
    )
    move_ids = fields.Many2many(
        'account.move',
        'secadora_cuadrilla_liquidacion_move_rel',
        'liquidacion_id',
        'move_id',
        string='Pagos (asientos)',
        copy=False,
        domain="[('state', '=', 'posted'), ('company_id', '=', company_id), "
               "('journal_id.type', 'in', ('bank', 'cash'))]",
        help='Asientos de banco o caja con los que se pagó esta liquidación.',
    )
    total_pagado = fields.Float(
        string='Total Pagado ($)',
        compute='_compute_pagos',
        store=True,
        digits=(12, 2),
    )
    saldo_por_pagar = fields.Float(
        string='Saldo por Pagar ($)',
        compute='_compute_pagos',
        store=True,
        digits=(12, 2),
    )
    cantidad_lineas = fields.Integer(
        string='Cantidad de Líneas',
        compute='_compute_totales',
        store=True,
    )
    state = fields.Selection([
        ('borrador', 'Borrador'),
        ('confirmado', 'Confirmado'),
        ('pagado', 'Pagado'),
        ('cancelado', 'Cancelado'),
    ], string='Estado', default='borrador', required=True, index=True, tracking=True)
    observaciones = fields.Text(string='Observaciones')
    usuario_id = fields.Many2one(
        'res.users',
        string='Responsable',
        default=lambda self: self.env.user,
        tracking=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'secadora.cuadrilla.liquidacion') or 'Nuevo'
        return super().create(vals_list)

    @api.depends('linea_ids.subtotal', 'deduccion_ids.monto')
    def _compute_totales(self):
        for rec in self:
            rec.total_servicios = sum(rec.linea_ids.mapped('subtotal'))
            rec.total_deducciones = sum(rec.deduccion_ids.mapped('monto'))
            rec.total_neto = rec.total_servicios - rec.total_deducciones
            rec.cantidad_lineas = len(rec.linea_ids)

    @staticmethod
    def _girado(move):
        """Lo que salió del banco o la caja en el asiento."""
        banco = move.line_ids.filtered(
            lambda l: l.account_id.account_type in ('asset_cash', 'liability_credit_card'))
        if banco:
            return -sum(banco.mapped('balance'))
        return move.amount_total

    @api.depends('total_neto', 'move_ids', 'move_ids.state', 'move_ids.amount_total')
    def _compute_pagos(self):
        for rec in self:
            rec.total_pagado = sum(
                rec._girado(m) for m in rec.move_ids if m.state == 'posted')
            rec.saldo_por_pagar = rec.total_neto - rec.total_pagado

    @api.constrains('move_ids', 'company_id')
    def _check_move_ids(self):
        for rec in self:
            for move in rec.move_ids:
                if move.company_id != rec.company_id:
                    raise ValidationError(
                        'El asiento %s es de otra empresa.' % move.name)
                otras = self.search([
                    ('move_ids', 'in', move.id), ('id', '!=', rec.id),
                    ('state', '!=', 'cancelado'),
                ], limit=1)
                if otras:
                    raise ValidationError(
                        'El asiento %s ya está cruzado con la liquidación %s.'
                        % (move.name, otras.name))

    def action_cruzar_pagos(self):
        """Con los asientos elegidos en "Pagos": si cubren el neto, queda pagada."""
        for rec in self:
            if rec.state != 'confirmado':
                raise UserError('Solo se cruzan pagos de liquidaciones confirmadas.')
            if not rec.move_ids:
                raise UserError('Elija en la pestaña "Pagos" los asientos del banco.')
            fmt = lambda v: '{:,.0f}'.format(v).replace(',', '.')
            if float_compare(rec.saldo_por_pagar, 0.0, precision_digits=0) < 0:
                raise UserError(
                    'Los pagos suman %s y la liquidación %s es por %s.'
                    % (fmt(rec.total_pagado), rec.name, fmt(rec.total_neto)))
            rec.message_post(body='Pagos cruzados: %s. Pagado %s de %s.' % (
                ', '.join(rec.move_ids.mapped('name')),
                fmt(rec.total_pagado), fmt(rec.total_neto)))
            if float_compare(rec.saldo_por_pagar, 0.0, precision_digits=0) == 0:
                rec.state = 'pagado'

    def action_confirmar(self):
        for rec in self:
            if not rec.linea_ids:
                raise UserError('Debe agregar al menos una línea de servicio antes de confirmar.')
            rec.state = 'confirmado'

    def action_pagar(self):
        for rec in self:
            if rec.state != 'confirmado':
                raise UserError('Solo se pueden marcar como pagadas liquidaciones confirmadas.')
            rec.state = 'pagado'

    def action_borrador(self):
        for rec in self:
            rec.state = 'borrador'

    def action_cancelar(self):
        for rec in self:
            if rec.state == 'pagado':
                raise UserError('No se puede cancelar una liquidación pagada.')
            rec.state = 'cancelado'

    def action_abrir_wizard_servicios(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cargar Servicios',
            'res_model': 'secadora.cuadrilla.cargar.servicios.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_liquidacion_id': self.id,
                'default_fecha_desde': self.fecha_desde,
                'default_fecha_hasta': self.fecha_hasta,
            },
        }
