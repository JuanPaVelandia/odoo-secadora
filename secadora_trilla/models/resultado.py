# -*- coding: utf-8 -*-

from odoo import models, fields, api


class TrillaResultado(models.Model):
    """Kilos de cada subproducto que devolvió la trilladora."""
    _name = 'secadora.trilla.resultado'
    _description = 'Resultado de trilla por subproducto'
    _order = 'sequence, id'

    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lote_id.company_id', store=True)
    currency_id = fields.Many2one(related='lote_id.currency_id')
    subproducto_id = fields.Many2one(
        'secadora.trilla.subproducto', string='Subproducto', required=True)
    sequence = fields.Integer(related='subproducto_id.sequence', store=True)
    producto_venta_id = fields.Many2one(
        related='subproducto_id.producto_venta_id', string='Se vende como')
    bultos = fields.Float(
        string='Bultos', digits=(12, 2),
        help='Si la trilladora reporta bultos, se convierten a kg con el peso '
             'del empaque del producto de venta.')
    kg = fields.Float(
        string='Kg', digits=(12, 0), compute='_compute_kg', store=True, readonly=False)
    porcentaje = fields.Float(
        string='% del seco', compute='_compute_porcentaje', store=True, digits=(12, 6))
    precio_manual = fields.Float(
        string='Precio fijo ($/kg)', digits=(12, 4),
        help='Si se llena, reemplaza el precio promedio de las ventas.')
    precio = fields.Float(
        string='Precio ($/kg)', compute='_compute_precio', store=True, digits=(12, 4),
        help='Precio fijo; si no hay, promedio ponderado de las ventas del '
             'producto en este lote; si no hay ventas, precio de referencia.')
    precio_origen = fields.Selection([
        ('manual', 'Fijo'),
        ('ventas', 'Ventas'),
        ('referencia', 'Referencia'),
    ], string='Origen del precio', compute='_compute_precio', store=True)
    valor = fields.Monetary(string='Valor', compute='_compute_precio', store=True)
    stock_move_id = fields.Many2one(
        'stock.move', string='Movimiento de inventario', readonly=True, copy=False)

    def write(self, vals):
        res = super().write(vals)
        if {'kg', 'bultos', 'subproducto_id'}.intersection(vals):
            lotes = self.mapped('lote_id')
            lotes._sincronizar_inventario()
            lotes.filtered(lambda l: l._inventario_activo())._recalcular_peps()
        return res

    def unlink(self):
        lotes = self.mapped('lote_id')
        res = super().unlink()
        # El movimiento es por producto (excelso y partido comparten el del
        # blanco): se rehace con las líneas que quedan.
        lotes._sincronizar_inventario()
        lotes.filtered(lambda l: l._inventario_activo())._recalcular_peps()
        return res

    @api.depends('bultos', 'subproducto_id.producto_venta_id.peso_empaque')
    def _compute_kg(self):
        for rec in self:
            peso = rec.subproducto_id.producto_venta_id.peso_empaque
            if rec.bultos and peso:
                rec.kg = rec.bultos * peso
            else:
                rec.kg = rec.kg

    @api.depends('kg', 'lote_id.kg_seco')
    def _compute_porcentaje(self):
        for rec in self:
            seco = rec.lote_id.kg_seco
            rec.porcentaje = rec.kg / seco if seco else 0.0

    @api.depends('kg', 'precio_manual',
                 'subproducto_id.producto_venta_id.precio_referencia',
                 'lote_id.asignacion_ids.kg', 'lote_id.asignacion_ids.valor',
                 'lote_id.asignacion_ids.producto_id')
    def _compute_precio(self):
        for rec in self:
            producto = rec.subproducto_id.producto_venta_id
            promedio = rec.lote_id._promedio_ventas(producto, 'valor') if rec.lote_id else None
            if rec.precio_manual:
                rec.precio, rec.precio_origen = rec.precio_manual, 'manual'
            elif promedio is not None:
                rec.precio, rec.precio_origen = promedio, 'ventas'
            else:
                rec.precio, rec.precio_origen = producto.precio_referencia, 'referencia'
            rec.valor = rec.kg * rec.precio
