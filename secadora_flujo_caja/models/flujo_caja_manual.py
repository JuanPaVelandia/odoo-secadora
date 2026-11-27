# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class FlujoCajaManual(models.Model):
    _name = 'secadora.flujo.caja.manual'
    _description = 'Movimiento previsto del flujo de caja'
    _order = 'fecha, id'

    name = fields.Char('Concepto', required=True)
    company_id = fields.Many2one(
        'res.company', string='Empresa', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    tipo = fields.Selection(
        [('ingreso', 'Ingreso'), ('egreso', 'Egreso')],
        string='Tipo', required=True, default='egreso')
    fecha = fields.Date('Fecha', required=True, default=fields.Date.context_today)
    monto = fields.Monetary('Valor', required=True)
    partner_id = fields.Many2one('res.partner', string='Tercero')
    repetir = fields.Selection(
        [('no', 'No se repite'), ('semanal', 'Cada semana'),
         ('quincenal', 'Cada 15 días'), ('mensual', 'Cada mes')],
        string='Repetición', required=True, default='no')
    hasta = fields.Date(
        'Repetir hasta',
        help='Última fecha en que se repite. Vacío: 12 meses desde la fecha.')
    nota = fields.Char('Nota')
    active = fields.Boolean(default=True)

    @api.constrains('monto', 'fecha', 'hasta')
    def _check_valores(self):
        for mov in self:
            if mov.monto <= 0:
                raise ValidationError('El valor debe ser positivo; el tipo dice si entra o sale.')
            if mov.hasta and mov.hasta < mov.fecha:
                raise ValidationError('"Repetir hasta" no puede ser anterior a la fecha.')


class FlujoCajaSaldo(models.Model):
    _name = 'secadora.flujo.caja.saldo'
    _description = 'Saldo real de banco o caja para el flujo de caja'
    _order = 'fecha desc, id desc'
    _rec_name = 'journal_id'

    company_id = fields.Many2one(
        'res.company', string='Empresa', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    journal_id = fields.Many2one(
        'account.journal', string='Banco o caja', required=True,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]")
    fecha = fields.Date('Fecha del saldo', required=True, default=fields.Date.context_today)
    saldo = fields.Monetary('Saldo real', required=True)
    nota = fields.Char('Nota')
