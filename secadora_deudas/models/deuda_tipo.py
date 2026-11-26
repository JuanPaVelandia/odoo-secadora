# -*- coding: utf-8 -*-
from odoo import fields, models


class SecadoraDeudaTipo(models.Model):
    _name = 'secadora.deuda.tipo'
    _description = 'Tipo de deuda'
    _order = 'sequence, name'

    name = fields.Char('Tipo de deuda', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    es_leasing = fields.Boolean(
        'Es leasing',
        help='Las deudas de este tipo financian equipos: en la deuda se '
             'piden los equipos y la opción de compra.',
    )

    _name_uniq = models.Constraint(
        'unique(name)',
        'Ya existe un tipo de deuda con ese nombre.',
    )
