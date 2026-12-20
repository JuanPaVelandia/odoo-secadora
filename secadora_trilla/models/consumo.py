# -*- coding: utf-8 -*-

from odoo import models, fields, api


class TrillaConsumo(models.Model):
    """Reparto PEPS del seco: cada lote de trilla consume los envíos de seco
    (pesajes "Servicio de trilla") del mismo dueño a la misma maquila,
    empezando por el más antiguo. De aquí sale el flete del seco del lote.
    Se rehace entero cuando cambia un envío o un lote."""
    _name = 'secadora.trilla.consumo'
    _description = 'Consumo PEPS de seco por trilla'
    _order = 'lote_id, fecha, id'

    company_id = fields.Many2one('res.company', string='Dueño', required=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    lugar_id = fields.Many2one('secadora.lugar', string='Maquila', required=True, index=True)
    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', required=True,
        ondelete='cascade', index=True)
    pesaje_id = fields.Many2one(
        'secadora.pesaje', string='Envío (pesaje)', ondelete='cascade', index=True,
        help='Vacío: la trilla usa más seco del que hay registrado como enviado.')
    fecha = fields.Date(string='Fecha del envío')
    placa = fields.Char(related='pesaje_id.placa_texto', string='Placa')
    kg = fields.Float(string='Kg', digits=(12, 2))
    flete = fields.Monetary(
        string='Flete', compute='_compute_flete', store=True,
        help='Parte del flete del envío que corresponde a estos kg.')

    @api.depends('kg', 'pesaje_id.peso_neto', 'pesaje_id.flete_ids.costo_total',
                 'pesaje_id.flete_ids.state')
    def _compute_flete(self):
        for rec in self:
            p = rec.pesaje_id.sudo()
            fletes = p.flete_ids.filtered(lambda f: f.state != 'cancelado')
            rec.flete = sum(fletes.mapped('costo_total')) * rec.kg / p.peso_neto \
                if p and p.peso_neto else 0.0

    @api.model
    def _recalcular(self, claves):
        """claves: {(company_id, lugar_id)}. Rehace el reparto de esas maquilas."""
        Pesaje = self.env['secadora.pesaje'].sudo()
        Lote = self.env['secadora.trilla.lote'].sudo()
        Consumo = self.sudo()
        self.env.flush_all()
        for company_id, lugar_id in claves:
            if not company_id or not lugar_id:
                continue
            Consumo.search([('company_id', '=', company_id), ('lugar_id', '=', lugar_id)]).unlink()
            envios = Pesaje.search([
                ('es_envio_trilla', '=', True), ('state', '=', 'completado'),
                ('destino_id', '=', lugar_id), ('peso_neto', '>', 0),
                '|', ('empresa_arroz_id', '=', company_id),
                '&', ('empresa_arroz_id', '=', False), ('company_id', '=', company_id),
            ], order='fecha, id')
            cola = [[p, p.peso_neto] for p in envios]
            lotes = Lote.search([('company_id', '=', company_id), ('lugar_trilla_id', '=', lugar_id),
                                 ('kg_seco', '>', 0)], order='fecha, id')
            vals = []
            for lote in lotes:
                restante = lote.kg_seco
                while restante > 0.0001:
                    while cola and cola[0][1] <= 0.0001:
                        cola.pop(0)
                    if cola:
                        pesaje, kg = cola[0][0], min(restante, cola[0][1])
                        cola[0][1] -= kg
                    else:
                        pesaje, kg = False, restante
                    vals.append({
                        'company_id': company_id, 'lugar_id': lugar_id, 'lote_id': lote.id,
                        'pesaje_id': pesaje.id if pesaje else False,
                        'fecha': pesaje.fecha if pesaje else False, 'kg': kg,
                    })
                    restante -= kg
            Consumo.create(vals)
