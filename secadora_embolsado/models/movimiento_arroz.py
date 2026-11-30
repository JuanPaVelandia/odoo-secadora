# -*- coding: utf-8 -*-

from odoo import models, fields


class MovimientoArroz(models.Model):
    _inherit = 'secadora.movimiento.arroz'

    tipo = fields.Selection(
        selection_add=[('embolsado', 'Embolsado')],
        ondelete={'embolsado': 'cascade'},
    )
    embolsado_viaje_id = fields.Many2one(
        'secadora.embolsado.viaje',
        string='Viaje de Embolsado',
        ondelete='set null',
        index=True,
    )
    pesaje_origen_id = fields.Many2one(
        'secadora.pesaje.origen.arroz',
        string='Salida por Pesaje',
        ondelete='set null',
        index=True,
        help='Línea de origen del pesaje de salida que descontó (o devolvió) este arroz.',
    )
    salida_revertida = fields.Boolean(
        string='Salida Revertida',
        default=False,
        help='El descuento de este movimiento ya fue devuelto a la tarjeta '
             '(o el movimiento es la devolución misma).',
    )
