# -*- coding: utf-8 -*-

from odoo import models, fields


class TrillaProducto(models.Model):
    """Producto comercial que sale de la trilla y se vende (bulto de arroz
    blanco al 11 %, cristal x 50, harina x 40...)."""
    _name = 'secadora.trilla.producto'
    _description = 'Producto de venta de trilla'
    _order = 'sequence, id'

    name = fields.Char(string='Producto', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    peso_empaque = fields.Float(
        string='Kg por bulto',
        digits=(12, 2),
        help='Kilos de cada bulto (50, 40...). Cero si sale a granel.',
    )
    precio_referencia = fields.Float(
        string='Precio de referencia ($/kg)',
        digits=(12, 2),
        help='Precio que se usa para valorar el producto mientras no tenga '
             'ventas en el lote de trilla.',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Producto de Odoo',
        domain=[('sale_ok', '=', True)],
        help='Producto con el que se factura y se lleva el inventario (en bultos; '
             'en kg si sale a granel). Sin producto, este artículo no entra al '
             'inventario ni se puede facturar.',
    )

    def _cantidad_inventario(self, kg):
        """Cantidad del inventario de Odoo para `kg`: bultos si el producto
        se empaca, kg si sale a granel."""
        self.ensure_one()
        return kg / self.peso_empaque if self.peso_empaque else kg


class TrillaSubproducto(models.Model):
    """Subproducto que reporta la trilladora (excelso, partido, cristal...)."""
    _name = 'secadora.trilla.subproducto'
    _description = 'Subproducto de trilla'
    _order = 'sequence, id'

    name = fields.Char(string='Subproducto', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    producto_venta_id = fields.Many2one(
        'secadora.trilla.producto',
        string='Se vende como',
        required=True,
        help='Producto con el que se vende. Su precio promedio de venta en el '
             'lote valora este subproducto (excelso y partido salen juntos '
             'como bulto de arroz blanco).',
    )
    en_rp = fields.Boolean(
        string='Cuenta en %RP',
        help='Rendimiento de pilada: excelso, partido, cristal, granza y rechazos.',
    )
    en_gp = fields.Boolean(
        string='Cuenta en %GP',
        help='Grano partido sobre la pilada: partido, cristal, granza y R.E cristal.',
    )
    en_ip = fields.Boolean(
        string='Cuenta en %IP',
        help='Índice de pilada (entero): excelso y R.E entero.',
    )
    en_partido_seco = fields.Boolean(
        string='Cuenta en %Partido (seco)',
        help='Partido sobre el seco: partido y cristal.',
    )
