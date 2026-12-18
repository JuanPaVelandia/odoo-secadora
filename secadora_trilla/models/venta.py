# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError


class TrillaVenta(models.Model):
    """Salida de producto trillado: venta a un cliente."""
    _name = 'secadora.trilla.venta'
    _inherit = ['secadora.trilla.flete.mixin']
    _description = 'Venta de producto de trilla'
    _order = 'fecha, id'

    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lote_id.company_id', store=True)
    currency_id = fields.Many2one(related='lote_id.currency_id')
    dueno_id = fields.Many2one(related='lote_id.dueno_id', store=True, string='Dueño')
    lote_state = fields.Selection(related='lote_id.state', string='Estado del lote')
    fecha = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    producto_id = fields.Many2one(
        'secadora.trilla.producto', string='Producto', required=True)
    tiquete = fields.Char(string='Tiquete')
    placa = fields.Char(string='Placa', compute='_compute_placa', store=True, readonly=False)
    destino_id = fields.Many2one(
        'secadora.lugar', string='Destino',
        help='A dónde va el producto. Con el lugar de la trilladora define la tarifa del flete.')
    cliente_id = fields.Many2one('res.partner', string='Cliente')
    bultos = fields.Float(string='Bultos', digits=(12, 2))
    kg = fields.Float(
        string='Kg', digits=(12, 0), compute='_compute_kg', store=True, readonly=False,
        help='Bultos × kg del empaque. Se puede escribir directo si sale a granel.')
    diferencia_kg = fields.Float(
        string='Diferencia de peso (kg)', digits=(12, 0),
        help='Kilos de más (+) o de menos (−) que reconoce el comprador.')
    precio_bulto = fields.Float(
        string='Precio por bulto', digits=(12, 2),
        help='Si se negocia por bulto, se convierte a $/kg con el peso del empaque.')
    precio_kg = fields.Float(
        string='Precio $/kg (sin IVA)', digits=(12, 4),
        compute='_compute_precio_kg', store=True, readonly=False)
    valor = fields.Monetary(string='Valor total', compute='_compute_valores', store=True)
    cargue_kg = fields.Float(string='Cargue $/kg', digits=(12, 4))
    cargue = fields.Monetary(string='Cargue y descargue', compute='_compute_valores', store=True)
    flete_kg = fields.Float(
        string='Flete $/kg', digits=(12, 4),
        help='Tarifa del flete si lo pagamos. Vacía: la tarifa de la ruta en Transporte.')
    flete = fields.Monetary(
        string='Flete', compute='_compute_flete', store=True,
        help='Lo que nos cuesta el transporte: el valor del flete enlazado, o kg × '
             'tarifa si aún no hay flete. Cero si no lo pagamos.')
    factura_id = fields.Many2one(
        'account.move', string='Factura', copy=False, index='btree_not_null',
        domain="[('move_type', '=', 'out_invoice'), ('company_id', '=', company_id)]",
        help='Factura de venta. Se crea con el botón Facturar del lote, o se '
             'enlaza una que ya exista.')
    factura_estado = fields.Selection(related='factura_id.state', string='Estado de la factura')
    stock_move_id = fields.Many2one(
        'stock.move', string='Movimiento de inventario', readonly=True, copy=False)
    observaciones = fields.Char(string='Observaciones')

    _CAMPOS_INVENTARIO = {'producto_id', 'kg', 'bultos', 'fecha', 'tiquete', 'cliente_id'}
    _CAMPOS_FLETE = {'pagamos_flete', 'vehiculo_id', 'destino_id', 'kg', 'bultos',
                     'fecha', 'flete_kg', 'producto_id'}

    @api.model_create_multi
    def create(self, vals_list):
        ventas = super().create(vals_list)
        ventas._sincronizar_inventario()
        ventas._sincronizar_flete()
        return ventas

    def write(self, vals):
        if self._CAMPOS_FACTURA.intersection(vals):
            facturadas = self.filtered(lambda v: v.factura_id and v.factura_id.state == 'posted')
            if facturadas:
                raise UserError(
                    'La venta del %s ya tiene la factura publicada %s. Pase la factura a '
                    'borrador antes de cambiar producto, kg o precio.' % (
                        facturadas[0].fecha, facturadas[0].factura_id.name))
        res = super().write(vals)
        if self._CAMPOS_INVENTARIO.intersection(vals):
            self._sincronizar_inventario()
        if self._CAMPOS_FLETE.intersection(vals):
            self._sincronizar_flete()
        return res

    def unlink(self):
        if self.filtered('factura_id'):
            raise UserError('No se puede borrar una venta que ya tiene factura.')
        self.mapped('stock_move_id')._trilla_anular()
        self.write({'pagamos_flete': False})
        return super().unlink()

    # --- Flete -------------------------------------------------------

    def _flete_ruta(self):
        return self.lote_id.lugar_trilla_id, self.destino_id

    def _flete_vals(self):
        vals = super()._flete_vals()
        vals['producto_id'] = self.producto_id.product_id.id
        vals['bultos'] = int(self.bultos or 0)
        if self.flete_kg:
            vals['tarifa_tipo'] = 'por_kg'
            vals['tarifa_unitaria'] = self.flete_kg
        return vals

    @api.depends('vehiculo_id')
    def _compute_placa(self):
        for rec in self:
            rec.placa = rec.vehiculo_id.placa or rec.placa

    @api.depends('pagamos_flete', 'kg', 'flete_kg', 'flete_id.costo_total', 'flete_id.state')
    def _compute_flete(self):
        for rec in self:
            if not rec.pagamos_flete:
                rec.flete = 0.0
            elif rec.flete_id and rec.flete_id.state != 'cancelado':
                rec.flete = rec.flete_id.costo_total
            else:
                rec.flete = rec.kg * rec.flete_kg

    _CAMPOS_FACTURA = {'producto_id', 'kg', 'diferencia_kg', 'precio_kg', 'precio_bulto', 'bultos'}

    def _referencia(self):
        self.ensure_one()
        partes = [self.lote_id.name, self.producto_id.name]
        if self.cliente_id:
            partes.append(self.cliente_id.name)
        if self.tiquete:
            partes.append('tiq. %s' % self.tiquete)
        return ' - '.join(partes)

    def _sincronizar_inventario(self):
        Move = self.env['stock.move']
        for rec in self:
            if not rec.lote_id._inventario_activo():
                continue
            rec.stock_move_id = Move._trilla_sincronizar(
                rec.stock_move_id, rec.lote_id, rec.producto_id.product_id,
                rec.kg, False, rec.fecha, rec._referencia())

    @api.depends('bultos', 'producto_id.peso_empaque')
    def _compute_kg(self):
        for rec in self:
            peso = rec.producto_id.peso_empaque
            if rec.bultos and peso:
                rec.kg = rec.bultos * peso
            else:
                rec.kg = rec.kg

    @api.depends('precio_bulto', 'producto_id.peso_empaque')
    def _compute_precio_kg(self):
        for rec in self:
            peso = rec.producto_id.peso_empaque
            if rec.precio_bulto and peso:
                rec.precio_kg = rec.precio_bulto / peso
            else:
                rec.precio_kg = rec.precio_kg

    @api.depends('kg', 'diferencia_kg', 'precio_kg', 'cargue_kg')
    def _compute_valores(self):
        for rec in self:
            rec.valor = (rec.kg + rec.diferencia_kg) * rec.precio_kg
            rec.cargue = rec.kg * rec.cargue_kg
