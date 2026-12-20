# -*- coding: utf-8 -*-

from odoo import models, fields, api

from .costo_plantilla import BASE_TIPO, TARIFA_ORIGEN


class TrillaCosto(models.Model):
    """Costo de la trilla: base × tarifa (× porcentaje)."""
    _name = 'secadora.trilla.costo'
    _description = 'Costo de trilla'
    _order = 'sequence, id'

    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lote_id.company_id', store=True)
    currency_id = fields.Many2one(related='lote_id.currency_id')
    name = fields.Char(string='Concepto', required=True)
    sequence = fields.Integer(default=10)
    base_tipo = fields.Selection(BASE_TIPO, string='Tipo de base', required=True, default='seco')
    subproducto_ids = fields.Many2many(
        'secadora.trilla.subproducto',
        'secadora_trilla_costo_subproducto_rel',
        'costo_id', 'subproducto_id',
        string='Subproductos')
    tarifa_origen = fields.Selection(
        TARIFA_ORIGEN, string='Origen de la tarifa', required=True, default='manual')
    tarifa_manual = fields.Float(string='Tarifa manual', digits=(12, 4))
    porcentaje = fields.Float(string='Porcentaje', digits=(12, 6))
    cantidad = fields.Float(
        string='Cantidad base', compute='_compute_valor', store=True, digits=(12, 2))
    tarifa = fields.Float(
        string='Tarifa', compute='_compute_valor', store=True, digits=(12, 4))
    valor = fields.Monetary(string='Valor', compute='_compute_valor', store=True)
    factura = fields.Char(string='Factura')
    move_id = fields.Many2one(
        'account.move', string='Factura de proveedor',
        domain="[('move_type', 'in', ('in_invoice', 'in_refund')), ('company_id', '=', company_id)]")

    @api.depends('base_tipo', 'subproducto_ids', 'tarifa_origen', 'tarifa_manual',
                 'porcentaje', 'lote_id.kg_seco',
                 'lote_id.resultado_ids.kg', 'lote_id.resultado_ids.valor',
                 'lote_id.resultado_ids.subproducto_id',
                 'subproducto_ids.producto_venta_id.peso_empaque',
                 'lote_id.asignacion_ids.kg', 'lote_id.asignacion_ids.flete',
                 'lote_id.asignacion_ids.cargue', 'lote_id.asignacion_ids.producto_id',
                 'lote_id.entrada_ids.pagamos_flete', 'lote_id.entrada_ids.flete_id.costo_total',
                 'lote_id.entrada_ids.flete_id.state')
    def _compute_valor(self):
        for rec in self:
            lote = rec.lote_id
            lineas = lote.resultado_ids.filtered(
                lambda r: r.subproducto_id in rec.subproducto_ids)
            if rec.base_tipo == 'seco':
                cantidad = lote.kg_seco
            elif rec.base_tipo == 'kg':
                cantidad = sum(lineas.mapped('kg'))
            elif rec.base_tipo == 'bultos':
                cantidad = sum(
                    r.kg / r.subproducto_id.producto_venta_id.peso_empaque
                    for r in lineas if r.subproducto_id.producto_venta_id.peso_empaque)
            elif rec.base_tipo == 'valor':
                cantidad = sum(lineas.mapped('valor'))
            else:
                cantidad = 1.0

            if rec.tarifa_origen == 'fletes_entradas':
                # Suma de los fletes del seco, repartida sobre la base: así el
                # valor da exactamente lo que se paga en Transporte.
                fletes = sum(e.flete_costo for e in lote.entrada_ids
                             if e.pagamos_flete and e.flete_id.state != 'cancelado')
                tarifa = fletes / cantidad if cantidad else 0.0
            elif rec.tarifa_origen in ('flete_ventas', 'cargue_ventas') and lote:
                productos = rec.subproducto_ids.mapped('producto_venta_id')
                campo = 'flete' if rec.tarifa_origen == 'flete_ventas' else 'cargue'
                tarifa = lote._promedio_ventas(productos, campo) or 0.0
            else:
                tarifa = rec.tarifa_manual

            rec.cantidad = cantidad
            rec.tarifa = tarifa
            rec.valor = cantidad * tarifa * (rec.porcentaje or 1.0)
