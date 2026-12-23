# -*- coding: utf-8 -*-

from datetime import datetime, time

from odoo import models, fields, api
from odoo.exceptions import UserError
from odoo.tools import float_compare


class StockLocation(models.Model):
    _inherit = 'stock.location'

    es_trilla = fields.Boolean(
        string='Ubicación de trilla',
        help='Donde queda el producto trillado mientras se vende (bodega de la maquila).')
    trilla_lugar_id = fields.Many2one(
        'secadora.lugar', string='Maquila de trilla', index='btree_not_null')

    @api.model
    def _trilla_ubicacion(self, company, lugar):
        """Ubicación interna del dueño en la maquila; se crea si no existe."""
        Location = self.sudo()
        ubicacion = Location.search([('es_trilla', '=', True), ('company_id', '=', company.id),
                                     ('trilla_lugar_id', '=', lugar.id)], limit=1)
        if not ubicacion:
            almacen = self.env['stock.warehouse'].sudo().search([('company_id', '=', company.id)], limit=1)
            ubicacion = Location.create({
                'name': 'Trilla %s' % lugar.name,
                'usage': 'internal',
                'company_id': company.id,
                'location_id': almacen.view_location_id.id if almacen else False,
                'es_trilla': True,
                'trilla_lugar_id': lugar.id,
            })
        return ubicacion

    @api.model
    def _trilla_produccion(self, company):
        return self.sudo().search(
            ['&', ('usage', '=', 'production'),
             '|', ('company_id', '=', company.id), ('company_id', '=', False)],
            order='company_id', limit=1)

    @api.model
    def _trilla_clientes(self, company):
        return self.sudo().search(
            ['&', ('usage', '=', 'customer'),
             '|', ('company_id', '=', company.id), ('company_id', '=', False)],
            order='company_id', limit=1)


class StockMove(models.Model):
    _inherit = 'stock.move'

    trilla_lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', readonly=True,
        copy=False, index='btree_not_null')

    @api.model
    def _trilla_sincronizar(self, move, company, lugar, producto, cantidad, entrada, fecha, referencia, lote=None):
        """Deja hecho un movimiento de `cantidad` (bultos, o kg a granel) y lo devuelve.

        Entrada: producción → ubicación de trilla. Salida: trilla → clientes.
        Un movimiento hecho no se borra: si cambia el producto o la cantidad
        llega a cero se deja en cero y se hace otro.
        """
        move = move.sudo()
        cantidad = max(cantidad or 0.0, 0.0)
        if move and (not cantidad or move.product_id != producto or move.company_id != company
                     or (move.location_dest_id if entrada else move.location_id).trilla_lugar_id != lugar):
            move._trilla_anular()
            move = move.browse()
        if not cantidad or not producto or not lugar:
            return move
        Location = self.env['stock.location']
        trilla = Location._trilla_ubicacion(company, lugar)
        otra = Location._trilla_produccion(company) if entrada else Location._trilla_clientes(company)
        if not otra:
            raise UserError('No se encontró la ubicación de %s para la empresa %s.' % (
                'producción' if entrada else 'clientes', company.name))
        if not move:
            move = self.sudo().with_company(company).create({
                'product_id': producto.id,
                'product_uom_qty': cantidad,
                'product_uom': producto.uom_id.id,
                'location_id': (otra if entrada else trilla).id,
                'location_dest_id': (trilla if entrada else otra).id,
                'company_id': company.id,
                'origin': referencia,
                'trilla_lote_id': lote.id if lote else False,
            })
            move._action_confirm()
            # En v19 un movimiento solo se valida si está "recogido".
            move.quantity = cantidad
            move.picked = True
            move._action_done()
            if move.state != 'done':
                raise UserError('No se pudo registrar el movimiento de inventario (%s).' % referencia)
        elif float_compare(move.quantity, cantidad, precision_rounding=move.product_uom.rounding or 0.01):
            move.quantity = cantidad
            move.product_uom_qty = cantidad
        if move.origin != referencia:
            move.origin = referencia
        fecha_hora = datetime.combine(fecha or fields.Date.context_today(self), time(12))
        if move.date != fecha_hora:
            move.write({'date': fecha_hora})
            move.move_line_ids.write({'date': fecha_hora})
        return move

    def _trilla_anular(self):
        for move in self.sudo():
            if move.state == 'done' and move.quantity:
                move.quantity = 0
            elif move.state not in ('done', 'cancel'):
                move._action_cancel()
