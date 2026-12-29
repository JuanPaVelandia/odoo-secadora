# -*- coding: utf-8 -*-

from odoo import models, fields, api


class OrdenServicioMermaEstimada(models.Model):
    _inherit = 'secadora.orden.servicio'

    # Dato interno: no se agrega a la liquidación que recibe el cliente.
    # Sin store: la base de datos no cambia y el valor sigue los parámetros
    # de humedad e impureza objetivo.
    merma_estimada = fields.Float(
        string='Merma Estimada (kg)',
        compute='_compute_merma_estimada',
        digits=(12, 2),
        help='Merma esperada según la humedad y las impurezas de cada pesaje de '
             'entrada, con la misma fórmula de doble descuento del tablero. En '
             'servicios sin secamiento solo cuenta la impureza. A los viajes sin '
             'humedad registrada se les aplica el promedio de los demás.',
    )
    merma_estimada_porcentaje = fields.Float(
        string='Merma Estimada (%)',
        compute='_compute_merma_estimada',
        digits=(5, 2),
    )
    merma_diferencia = fields.Float(
        string='Real − Estimada (kg)',
        compute='_compute_merma_estimada',
        digits=(12, 2),
        help='Positiva: se perdió más de lo estimado. Negativa: se perdió menos.',
    )
    merma_kg_sin_humedad = fields.Float(
        string='Kg sin humedad registrada',
        compute='_compute_merma_estimada',
        digits=(12, 2),
    )

    @api.depends('pesaje_entrada_ids.peso_neto', 'pesaje_entrada_ids.humedad',
                 'pesaje_entrada_ids.impurezas', 'tipo_servicio',
                 'merma_real', 'peso_salida_real')
    def _compute_merma_estimada(self):
        Posicion = self.env['secadora.posicion.arroz']
        for record in self:
            con_secado = record.tipo_servicio != 'prelimpieza'
            medidos = record.pesaje_entrada_ids.filtered(lambda p: p.humedad > 0)
            kg_total = sum(record.pesaje_entrada_ids.mapped('peso_neto'))
            kg_medidos = sum(medidos.mapped('peso_neto'))
            fraccion = 0.0
            if kg_medidos:
                kg_secos = sum(
                    p.peso_neto * Posicion._factor_doble_descuento(
                        p.humedad if con_secado else 0.0, p.impurezas)
                    for p in medidos)
                fraccion = 1.0 - kg_secos / kg_medidos
            record.merma_estimada = kg_total * fraccion
            record.merma_estimada_porcentaje = fraccion * 100.0
            record.merma_kg_sin_humedad = kg_total - kg_medidos
            record.merma_diferencia = (
                record.merma_real - record.merma_estimada
                if kg_medidos and record.peso_salida_real else 0.0)
