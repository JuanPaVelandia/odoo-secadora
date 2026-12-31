# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    ev_dian_desde = fields.Date(
        'Eventos DIAN desde',
        help='Facturas de compra con esta fecha o posterior. Vacío: la empresa no participa.')
    ev_dian_activo = fields.Boolean(
        'Enviar acuses automáticamente',
        help='Apagado: solo consulta y clasifica. Encendido: envía los eventos a la DIAN.')
    ev_dian_firmante_id = fields.Many2one('res.partner', 'Quién recibe')
    ev_dian_nombres = fields.Char('Nombres')
    ev_dian_apellidos = fields.Char('Apellidos')
    ev_dian_cargo = fields.Char('Cargo')

    def _ev_dian_firmante_listo(self):
        self.ensure_one()
        return bool(self.ev_dian_firmante_id.vat_co and self.ev_dian_nombres
                    and self.ev_dian_apellidos and self.ev_dian_cargo)
