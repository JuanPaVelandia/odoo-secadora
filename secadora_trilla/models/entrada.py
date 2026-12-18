# -*- coding: utf-8 -*-

from odoo import models, fields, api


class TrillaEntrada(models.Model):
    """Viaje de seco enviado a la trilladora."""
    _name = 'secadora.trilla.entrada'
    _inherit = ['secadora.trilla.flete.mixin']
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
        string='Fecha', compute='_compute_fecha', store=True, readonly=False)
    tiquete = fields.Char(string='Tiquete')
    origen_id = fields.Many2one(
        'secadora.lugar', string='Origen', compute='_compute_origen_id',
        store=True, readonly=False,
        help='De dónde sale el seco. Con el lugar de la trilladora define la tarifa del flete.')
    vehiculo_id = fields.Many2one(
        'secadora.vehiculo', string='Vehículo', compute='_compute_vehiculo_id',
        store=True, readonly=False)
    placa = fields.Char(
        string='Placa', compute='_compute_placa', store=True, readonly=False)
    kg = fields.Float(
        string='Kg', digits=(12, 0), compute='_compute_kg',
        store=True, readonly=False)
    flete_costo = fields.Float(
        related='flete_id.costo_total', string='Valor flete', digits=(12, 0))
    observaciones = fields.Char(string='Observaciones')

    _CAMPOS_FLETE = {'pagamos_flete', 'pesaje_id', 'vehiculo_id', 'origen_id', 'kg', 'fecha'}

    # Un compute por campo: si varios campos comparten método y uno viene
    # en el create, Odoo no calcula los demás.
    @api.depends('pesaje_id')
    def _compute_fecha(self):
        for rec in self:
            rec.fecha = rec.pesaje_id.fecha or rec.fecha or fields.Date.context_today(rec)

    @api.depends('pesaje_id')
    def _compute_kg(self):
        for rec in self:
            rec.kg = rec.pesaje_id.peso_neto or rec.kg

    @api.depends('pesaje_id')
    def _compute_vehiculo_id(self):
        for rec in self:
            rec.vehiculo_id = rec.pesaje_id.vehiculo_id or rec.vehiculo_id

    @api.depends('pesaje_id', 'lote_id.origen_seco_id')
    def _compute_origen_id(self):
        for rec in self:
            rec.origen_id = rec.pesaje_id.origen_id or rec.origen_id or rec.lote_id.origen_seco_id

    @api.depends('vehiculo_id', 'pesaje_id')
    def _compute_placa(self):
        for rec in self:
            rec.placa = (rec.vehiculo_id.placa or rec.pesaje_id.placa_texto
                         or rec.placa)

    # --- Flete -------------------------------------------------------

    def _flete_ruta(self):
        return self.origen_id, self.lote_id.lugar_trilla_id

    def _flete_existente(self):
        return self.pesaje_id.sudo().flete_ids.filtered(lambda f: f.state != 'cancelado')[:1]

    def _flete_vals(self):
        vals = super()._flete_vals()
        if self.pesaje_id:
            vals['pesaje_id'] = self.pesaje_id.id
            vals['producto_id'] = self.pesaje_id.producto_id.id
            vals['variedad_id'] = self.pesaje_id.variedad_id.id
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        entradas = super().create(vals_list)
        entradas._sincronizar_flete()
        return entradas

    def write(self, vals):
        res = super().write(vals)
        if self._CAMPOS_FLETE.intersection(vals):
            self._sincronizar_flete()
        return res

    def unlink(self):
        self.write({'pagamos_flete': False})
        return super().unlink()
