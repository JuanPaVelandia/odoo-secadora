# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError


class TrillaVenta(models.Model):
    """Venta de producto trillado. Sale del inventario único del dueño;
    a qué trilla corresponde lo decide el reparto PEPS."""
    _name = 'secadora.trilla.venta'
    _inherit = ['secadora.trilla.flete.mixin']
    _description = 'Venta de producto de trilla'
    _order = 'fecha desc, id desc'

    name = fields.Char(
        string='Número', required=True, copy=False, readonly=True,
        index=True, default=lambda self: 'Nuevo')
    company_id = fields.Many2one(
        'res.company', string='Dueño', required=True, index=True,
        help='Empresa dueña del arroz: de su inventario sale la venta y a su nombre se factura.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    dueno_id = fields.Many2one(related='company_id.partner_id', store=True, string='Contacto del dueño')
    fecha = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    producto_id = fields.Many2one(
        'secadora.trilla.producto', string='Producto', required=True)
    cosecha_id = fields.Many2one(
        'account.analytic.account', string='Cosecha',
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha(),
        help='Analítica de la factura.')
    tiquete = fields.Char(string='Tiquete')
    placa = fields.Char(string='Placa', compute='_compute_placa', store=True, readonly=False)
    origen_id = fields.Many2one(
        'secadora.lugar', string='Maquila', required=True,
        domain=[('es_trilladora', '=', True)],
        default=lambda self: self.env['secadora.lugar'].search([('es_trilladora', '=', True)], limit=1),
        help='Maquila de cuya bodega sale el producto.')
    destino_id = fields.Many2one(
        'secadora.lugar', string='Destino',
        help='A dónde va el producto. Con el origen define la tarifa del flete.')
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
        help='Factura de venta. Se crea con "Facturar" o se enlaza una que ya exista.')
    factura_estado = fields.Selection(related='factura_id.state', string='Estado de la factura')
    stock_move_id = fields.Many2one(
        'stock.move', string='Movimiento de inventario', readonly=True, copy=False)
    asignacion_ids = fields.One2many(
        'secadora.trilla.asignacion', 'venta_id', string='Trillas (PEPS)', readonly=True)
    lotes_txt = fields.Char(
        string='Trillas', compute='_compute_lotes_txt',
        help='Lotes de trilla de los que sale la venta según PEPS. '
             '"Pendiente" = aún no hay trilla liquidada que la cubra.')
    observaciones = fields.Char(string='Observaciones')

    _CAMPOS_INVENTARIO = {'producto_id', 'kg', 'bultos', 'fecha', 'tiquete', 'cliente_id',
                          'company_id', 'origen_id'}
    _CAMPOS_FLETE = {'pagamos_flete', 'vehiculo_id', 'origen_id', 'destino_id', 'kg', 'bultos',
                     'fecha', 'flete_kg', 'producto_id', 'company_id'}
    _CAMPOS_PEPS = {'company_id', 'origen_id', 'producto_id', 'fecha', 'kg', 'bultos', 'diferencia_kg',
                    'precio_kg', 'precio_bulto', 'cargue_kg', 'flete_kg', 'pagamos_flete'}
    _CAMPOS_FACTURA = {'producto_id', 'kg', 'diferencia_kg', 'precio_kg', 'precio_bulto',
                       'bultos', 'company_id'}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code(
                    'secadora.trilla.venta') or 'Nuevo'
        ventas = super().create(vals_list)
        ventas._sincronizar_inventario()
        ventas._sincronizar_flete()
        ventas._recalcular_peps()
        return ventas

    def write(self, vals):
        if self._CAMPOS_FACTURA.intersection(vals):
            facturadas = self.filtered(lambda v: v.factura_id and v.factura_id.state == 'posted')
            if facturadas:
                raise UserError(
                    'La venta %s ya tiene la factura publicada %s. Pase la factura a '
                    'borrador antes de cambiar producto, kg o precio.' % (
                        facturadas[0].name, facturadas[0].factura_id.name))
        antes = self._claves_peps() if self._CAMPOS_PEPS.intersection(vals) else None
        res = super().write(vals)
        if self._CAMPOS_INVENTARIO.intersection(vals):
            self._sincronizar_inventario()
        if self._CAMPOS_FLETE.intersection(vals):
            self._sincronizar_flete()
        if antes is not None:
            self._recalcular_peps(antes)
        return res

    def unlink(self):
        if self.filtered('factura_id'):
            raise UserError('No se puede borrar una venta que ya tiene factura.')
        claves = self._claves_peps()
        self.mapped('stock_move_id')._trilla_anular()
        self.write({'pagamos_flete': False})
        res = super().unlink()
        self.env['secadora.trilla.venta']._recalcular_peps(claves)
        return res

    # --- PEPS ----------------------------------------------------------

    def _claves_peps(self):
        return {(v.company_id.id, v.producto_id.id) for v in self}

    def _recalcular_peps(self, claves_extra=None):
        claves = self._claves_peps() | set(claves_extra or ())
        por_empresa = {}
        for company_id, producto_id in claves:
            if company_id and producto_id:
                por_empresa.setdefault(company_id, set()).add(producto_id)
        Asig = self.env['secadora.trilla.asignacion']
        for company_id, productos in por_empresa.items():
            self.flush_model()
            Asig._recalcular(self.env['res.company'].browse(company_id),
                             self.env['secadora.trilla.producto'].browse(list(productos)))

    @api.depends('asignacion_ids.lote_id', 'asignacion_ids.kg')
    def _compute_lotes_txt(self):
        for rec in self:
            partes = []
            for a in rec.asignacion_ids:
                partes.append('%s %s kg' % (a.lote_id.name or 'Pendiente', '{:,.0f}'.format(a.kg).replace(',', '.')))
            rec.lotes_txt = ', '.join(partes)

    # --- Inventario y flete ------------------------------------------

    def _referencia(self):
        self.ensure_one()
        partes = [self.name, self.producto_id.name]
        if self.cliente_id:
            partes.append(self.cliente_id.name)
        if self.tiquete:
            partes.append('tiq. %s' % self.tiquete)
        return ' - '.join(partes)

    def _sincronizar_inventario(self):
        Move = self.env['stock.move']
        for rec in self:
            rec.stock_move_id = Move._trilla_sincronizar(
                rec.stock_move_id, rec.company_id, rec.origen_id, rec.producto_id.product_id,
                rec.producto_id._cantidad_inventario(rec.kg), False, rec.fecha, rec._referencia())

    def _flete_empresa(self):
        return self.company_id

    def _flete_ruta(self):
        return self.origen_id, self.destino_id

    def _flete_enlace(self):
        return {'trilla_venta_id': self.id}

    def _flete_vals(self):
        vals = super()._flete_vals()
        vals['producto_id'] = self.producto_id.product_id.id
        vals['bultos'] = int(self.bultos or 0)
        if self.flete_kg:
            vals['tarifa_tipo'] = 'por_kg'
            vals['tarifa_unitaria'] = self.flete_kg
        return vals

    # --- Cálculos ------------------------------------------------------

    @api.depends('vehiculo_id')
    def _compute_placa(self):
        for rec in self:
            rec.placa = rec.vehiculo_id.placa or rec.placa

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

    @api.depends('pagamos_flete', 'kg', 'flete_kg', 'flete_id.costo_total', 'flete_id.state')
    def _compute_flete(self):
        for rec in self:
            if not rec.pagamos_flete:
                rec.flete = 0.0
            elif rec.flete_id and rec.flete_id.state != 'cancelado':
                rec.flete = rec.flete_id.costo_total
            else:
                rec.flete = rec.kg * rec.flete_kg
