# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError


class SecadoraLugar(models.Model):
    _inherit = 'secadora.lugar'

    es_trilladora = fields.Boolean(
        string='Maquila de trilla',
        help='Molino que nos presta el servicio de trilla (Fedearroz, etc.). Allí '
             'se acumula el seco que enviamos y el producto que nos devuelven.')
    trilladora_partner_id = fields.Many2one(
        'res.partner', string='Contacto de la trilladora',
        help='Proveedor que factura la trilla.')

    @api.model
    def _trilla_marcar_fedearroz(self):
        self.search([('name', '=ilike', 'FEDEARROZ PLANTA PORE')]).write({'es_trilladora': True})


class SecadoraPesaje(models.Model):
    _inherit = 'secadora.pesaje'

    es_envio_trilla = fields.Boolean(
        string='Envío a trilla', compute='_compute_es_envio_trilla', store=True, readonly=False,
        index=True, tracking=True,
        help='El seco de esta salida queda en la maquila para trillar: suma al seco del '
             'dueño allá. Independiente del tipo de operación (puede ser la salida de un '
             'secamiento). Se marca solo en las salidas a una maquila con arroz de una de '
             'nuestras empresas; se puede corregir a mano.')
    trilla_consumo_ids = fields.One2many(
        'secadora.trilla.consumo', 'pesaje_id', string='Trillas que consumen este envío')

    @api.depends('tipo_operacion_id', 'direccion', 'destino_id', 'empresa_arroz_id')
    def _compute_es_envio_trilla(self):
        tipo = self.env.ref('secadora_trilla.tipo_operacion_trilla', raise_if_not_found=False)
        for rec in self:
            salida = rec.direccion == 'salida'
            rec.es_envio_trilla = salida and (
                (bool(tipo) and rec.tipo_operacion_id == tipo)
                or (rec.destino_id.es_trilladora and bool(rec.empresa_arroz_id)))

    @api.constrains('es_envio_trilla', 'destino_id', 'direccion')
    def _check_destino_trilla(self):
        for rec in self:
            if rec.es_envio_trilla and rec.direccion != 'salida':
                raise ValidationError('Solo un pesaje de salida puede ser envío a trilla.')
            if rec.es_envio_trilla and rec.destino_id and not rec.destino_id.es_trilladora:
                raise ValidationError(
                    'Un envío a trilla debe tener como destino una maquila de trilla. '
                    '"%s" no está marcado como maquila (Báscula › Trilla › Configuración › '
                    'Maquilas).' % rec.destino_id.name)

    def _trilla_dueno(self):
        self.ensure_one()
        return self.empresa_arroz_id or self.company_id

    _CAMPOS_TRILLA = {'es_envio_trilla', 'state', 'peso_neto', 'peso_bruto', 'peso_tara', 'tipo_operacion_id',
                      'direccion', 'destino_id', 'empresa_arroz_id', 'fecha', 'company_id'}

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        claves = recs.filtered(lambda p: p.es_envio_trilla and p.state == 'completado')._trilla_claves()
        if claves:
            self.env['secadora.trilla.consumo']._recalcular(claves)
        return recs

    def write(self, vals):
        claves = None
        if self._CAMPOS_TRILLA.intersection(vals):
            claves = self.filtered('es_envio_trilla')._trilla_claves()
        res = super().write(vals)
        if claves is not None:
            claves |= self.filtered('es_envio_trilla')._trilla_claves()
            if claves:
                self.env['secadora.trilla.consumo']._recalcular(claves)
        return res

    def unlink(self):
        claves = self.filtered('es_envio_trilla')._trilla_claves()
        res = super().unlink()
        if claves:
            self.env['secadora.trilla.consumo']._recalcular(claves)
        return res

    def _trilla_claves(self):
        return {(p._trilla_dueno().id, p.destino_id.id) for p in self if p.destino_id}
