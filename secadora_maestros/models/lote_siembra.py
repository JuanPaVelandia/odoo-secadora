# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError


class SecadoraLoteSiembra(models.Model):
    """Lo que se sembró de un lote en una cosecha.

    Nadie escoge una siembra al registrar un pesaje o una labor: se escoge el
    lote y la cosecha, y esa pareja es la siembra. Por eso los rendimientos
    son por lote y cosecha, no solo por lote.
    """
    _name = 'secadora.lote.siembra'
    _description = 'Hectáreas sembradas de un lote padre en una cosecha'
    _order = 'cosecha_id desc, finca_id, lote_id'

    _lote_cosecha_unique = models.Constraint(
        'UNIQUE(lote_id, cosecha_id)',
        'Ese lote padre ya tiene sus hectáreas anotadas en esa cosecha: corrija esa fila.',
    )

    lote_id = fields.Many2one(
        'secadora.lote',
        string='Lote padre',
        required=True,
        index=True,
        ondelete='cascade',
    )
    finca_id = fields.Many2one(
        related='lote_id.finca_id',
        string='Finca',
        store=True,
        index=True,
    )
    cosecha_id = fields.Many2one(
        'account.analytic.account',
        string='Cosecha',
        required=True,
        index=True,
        ondelete='restrict',
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha(),
    )
    hectareas = fields.Float(
        string='Hectáreas sembradas',
        digits=(10, 2),
        required=True,
        help='Cuántas hectáreas de este lote padre se sembraron en esta '
             'cosecha. Con este número se calcula el rendimiento por hectárea. '
             'Cero si no se sembró.',
    )
    hectareas_referencia = fields.Float(
        related='lote_id.hectareas',
        string='Hectáreas normales del lote',
    )
    fecha_siembra = fields.Date(string='Fecha de siembra')
    notes = fields.Char(string='Notas')

    @api.depends('lote_id.name', 'cosecha_id.name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s · %s' % (rec.lote_id.name or '', rec.cosecha_id.name or '')

    @api.constrains('hectareas')
    def _check_hectareas(self):
        for rec in self:
            if rec.hectareas < 0:
                raise ValidationError('Las hectáreas sembradas no pueden ser negativas.')

    @api.onchange('lote_id')
    def _onchange_lote_id(self):
        if self.lote_id and not self.hectareas:
            self.hectareas = self.lote_id._hectareas_referencia()

    @api.model_create_multi
    def create(self, vals_list):
        # Sin área explícita, la de referencia: así crear la siembra de un
        # lote que no cambió es escoger el lote y guardar.
        for vals in vals_list:
            if 'hectareas' not in vals and vals.get('lote_id'):
                vals['hectareas'] = self.env['secadora.lote'].browse(
                    vals['lote_id'])._hectareas_referencia()
        return super().create(vals_list)
