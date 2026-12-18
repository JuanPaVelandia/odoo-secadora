# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError


class TrillaFacturarWizard(models.TransientModel):
    """Crea las facturas de venta (en borrador) de las ventas de trilla:
    una factura por cliente, en la empresa dueña del arroz."""
    _name = 'secadora.trilla.facturar.wizard'
    _description = 'Facturar ventas de trilla'

    venta_ids = fields.Many2many('secadora.trilla.venta', string='Ventas')
    company_id = fields.Many2one('res.company', compute='_compute_company_id')
    journal_id = fields.Many2one(
        'account.journal', string='Diario', required=True,
        domain="[('type', '=', 'sale'), ('company_id', '=', company_id)]")
    fecha_factura = fields.Date(
        string='Fecha de la factura',
        help='Si se deja vacía, cada factura toma la fecha de la última venta que incluye.')

    @api.depends('venta_ids')
    def _compute_company_id(self):
        for rec in self:
            rec.company_id = rec.venta_ids[:1].company_id

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'journal_id' in fields_list and not res.get('journal_id'):
            ids = self.env.context.get('default_venta_ids') or []
            company = self.env['secadora.trilla.venta'].browse(ids)[:1].company_id
            if company:
                diarios = self.env['account.journal'].search(
                    [('type', '=', 'sale'), ('company_id', '=', company.id)])
                diario = diarios.filtered(lambda j: j.code == 'FVAR')[:1] or diarios[:1]
                res['journal_id'] = diario.id
        return res

    def _validar(self):
        ventas = self.venta_ids
        if not ventas:
            raise UserError('No hay ventas por facturar.')
        if len(ventas.mapped('company_id')) > 1:
            raise UserError('Las ventas son de dueños distintos: facture cada lote por separado.')
        ya = ventas.filtered('factura_id')
        if ya:
            raise UserError('La venta del %s (%s) ya tiene factura.' % (ya[0].fecha, ya[0].producto_id.name))
        sin_cliente = ventas.filtered(lambda v: not v.cliente_id)
        if sin_cliente:
            raise UserError('La venta del %s (%s) no tiene cliente.' % (
                sin_cliente[0].fecha, sin_cliente[0].producto_id.name))
        sin_producto = ventas.mapped('producto_id').filtered(lambda p: not p.product_id)
        if sin_producto:
            raise UserError(
                'El producto "%s" no tiene producto de Odoo. Configúrelo en '
                'Trilla › Configuración › Productos de venta.' % sin_producto[0].name)
        sin_precio = ventas.filtered(lambda v: not v.precio_kg)
        if sin_precio:
            raise UserError('La venta del %s (%s) no tiene precio.' % (
                sin_precio[0].fecha, sin_precio[0].producto_id.name))

    def _linea(self, venta):
        nombre = '%s - %s' % (venta.producto_id.name, venta.lote_id.name)
        detalles = [d for d in (venta.placa and 'placa %s' % venta.placa,
                                venta.tiquete and 'tiquete %s' % venta.tiquete) if d]
        if detalles:
            nombre += ' (%s)' % ', '.join(detalles)
        vals = {
            'product_id': venta.producto_id.product_id.id,
            'name': nombre,
            'quantity': venta.kg + venta.diferencia_kg,
            'price_unit': venta.precio_kg,
        }
        cosecha = venta.lote_id.cosecha_id
        if cosecha:
            vals['analytic_distribution'] = {str(cosecha.id): 100}
        return vals

    def action_facturar(self):
        self.ensure_one()
        self._validar()
        company = self.company_id
        Move = self.env['account.move'].with_company(company)
        facturas = self.env['account.move']
        for cliente in self.venta_ids.mapped('cliente_id'):
            ventas = self.venta_ids.filtered(lambda v: v.cliente_id == cliente).sorted('fecha')
            factura = Move.create({
                'move_type': 'out_invoice',
                'company_id': company.id,
                'journal_id': self.journal_id.id,
                'partner_id': cliente.id,
                'invoice_date': self.fecha_factura or ventas[-1].fecha,
                'invoice_origin': ', '.join(sorted(set(ventas.mapped('lote_id.name')))),
                'invoice_line_ids': [(0, 0, self._linea(v)) for v in ventas],
            })
            ventas.write({'factura_id': factura.id})
            for lote in ventas.mapped('lote_id'):
                lote.message_post(body='Factura en borrador %s para %s (%s ventas).' % (
                    factura.display_name, cliente.name, len(ventas.filtered(lambda v: v.lote_id == lote))))
            facturas |= factura
        accion = {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'name': 'Facturas de trilla',
        }
        if len(facturas) == 1:
            accion.update(view_mode='form', res_id=facturas.id)
        else:
            accion.update(view_mode='list,form', domain=[('id', 'in', facturas.ids)])
        return accion
