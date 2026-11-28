# -*- coding: utf-8 -*-

from odoo import models, fields


class SecadoraLoteSiembra(models.Model):
    # La siembra vive en secadora_maestros, que está debajo de este módulo y
    # no conoce las variedades de arroz.
    _inherit = 'secadora.lote.siembra'

    variedad_id = fields.Many2one(
        'secadora.variedad.arroz',
        string='Variedad sembrada',
        ondelete='restrict',
    )
