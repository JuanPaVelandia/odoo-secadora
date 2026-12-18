# -*- coding: utf-8 -*-

from odoo import models, fields, api


class TrillaEntrada(models.Model):
    """Viaje de seco enviado a la trilladora."""
    _name = 'secadora.trilla.entrada'
    _description = 'Entrada de seco a trilla'
    _order = 'fecha, id'

    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lote_id.company_id', store=True)
    pesaje_id = fields.Many2one(
        'secadora.pesaje', string='Pesaje de salida',
        domain="[('direccion', '=', 'salida'), ('state', '=', 'completado')]",
        help='Pesaje de la báscula con el que salió el seco hacia la trilladora.')
    fecha = fields.Date(
        string='Fecha', compute='_compute_desde_pesaje', store=True, readonly=False)
    tiquete = fields.Char(string='Tiquete')
    placa = fields.Char(
        string='Placa', compute='_compute_desde_pesaje', store=True, readonly=False)
    kg = fields.Float(
        string='Kg', digits=(12, 0), compute='_compute_desde_pesaje',
        store=True, readonly=False)
    observaciones = fields.Char(string='Observaciones')

    @api.depends('pesaje_id')
    def _compute_desde_pesaje(self):
        for rec in self:
            p = rec.pesaje_id
            if p:
                rec.fecha = p.fecha
                rec.placa = p.vehiculo_id.placa or p.placa_texto
                rec.kg = p.peso_neto
            else:
                rec.fecha = rec.fecha or fields.Date.context_today(rec)
                rec.placa = rec.placa
                rec.kg = rec.kg
