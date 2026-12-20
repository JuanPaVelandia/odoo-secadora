# -*- coding: utf-8 -*-

from odoo import models, fields

BASE_TIPO = [
    ('seco', 'Kg de seco'),
    ('kg', 'Kg de subproductos'),
    ('bultos', 'Bultos de subproductos'),
    ('valor', 'Valor de subproductos ($)'),
    ('fijo', 'Valor fijo'),
]

TARIFA_ORIGEN = [
    ('manual', 'Manual'),
    ('fletes_entradas', 'Fletes de los envíos de seco (PEPS)'),
    ('flete_ventas', 'Flete promedio de las ventas'),
    ('cargue_ventas', 'Cargue promedio de las ventas'),
]


class TrillaCostoPlantilla(models.Model):
    """Costos que se cargan a cada lote nuevo, con su tarifa por defecto."""
    _name = 'secadora.trilla.costo.plantilla'
    _description = 'Costo estándar de trilla'
    _order = 'sequence, id'

    name = fields.Char(string='Concepto', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    base_tipo = fields.Selection(BASE_TIPO, string='Tipo de base', required=True, default='seco')
    subproducto_ids = fields.Many2many(
        'secadora.trilla.subproducto',
        'secadora_trilla_costo_plantilla_subproducto_rel',
        'plantilla_id', 'subproducto_id',
        string='Subproductos',
        help='Subproductos que forman la base (no aplica para seco ni fijo).',
    )
    tarifa_origen = fields.Selection(
        TARIFA_ORIGEN, string='Tarifa', required=True, default='manual')
    tarifa_manual = fields.Float(string='Tarifa por defecto', digits=(12, 4))
    porcentaje = fields.Float(
        string='Porcentaje',
        digits=(12, 6),
        help='Si se llena, valor = base × tarifa × porcentaje '
             '(ICA 0,6 %, cuota de fomento 0,5 %).',
    )
