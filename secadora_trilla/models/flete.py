# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError

# Estados en los que el flete todavía se puede corregir desde la trilla.
ESTADOS_EDITABLES = ('borrador', 'confirmado', 'en_ruta', 'entregado')


class SecadoraFlete(models.Model):
    _inherit = 'secadora.flete'

    trilla_lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', index='btree_not_null',
        copy=False, readonly=True,
        help='Lote de trilla cuyo viaje (envío de seco o venta) paga este flete.')
    trilla_venta_id = fields.Many2one(
        'secadora.trilla.venta', string='Venta de trilla', index='btree_not_null',
        copy=False, readonly=True)
    trilla_creado = fields.Boolean(
        string='Creado desde trilla', copy=False, readonly=True,
        help='El flete lo creó el módulo de trilla (no vino de un pesaje).')


class TrillaFleteMixin(models.AbstractModel):
    """Lo común de entradas y ventas: decidir si pagamos el flete y
    mantener el flete de Transporte enlazado al viaje."""
    _name = 'secadora.trilla.flete.mixin'
    _description = 'Viaje de trilla con flete'

    pagamos_flete = fields.Boolean(
        string='Pagamos el flete',
        help='Marcado: el transporte de este viaje lo paga el dueño del arroz; '
             'se crea (o se enlaza) el flete en Transporte y su valor va a los '
             'costos del lote. Sin marcar: lo paga la trilladora o el comprador.')
    vehiculo_id = fields.Many2one('secadora.vehiculo', string='Vehículo')
    flete_id = fields.Many2one(
        'secadora.flete', string='Flete en Transporte', copy=False, readonly=True, index='btree_not_null')
    flete_estado = fields.Selection(related='flete_id.state', string='Estado del flete')

    # Lo que cada modelo define: ruta, peso y datos del flete.
    def _flete_ruta(self):
        raise NotImplementedError

    def _flete_empresa(self):
        return self.lote_id.company_id

    def _flete_enlace(self):
        """Campos del flete que lo enlazan al viaje de trilla."""
        return {'trilla_lote_id': self.lote_id.id}

    def _flete_existente(self):
        """Flete que ya existe para el viaje (p. ej. el del pesaje)."""
        return self.env['secadora.flete']

    def _flete_vals(self):
        self.ensure_one()
        empresa = self._flete_empresa()
        origen, destino = self._flete_ruta()
        vals = {
            'company_id': empresa.id,
            'fecha': self.fecha,
            'tercero_id': empresa.partner_id.id,
            'pago_flete': 'agricultor',
            'vehiculo_id': self.vehiculo_id.id,
            'conductor_id': self.vehiculo_id.conductor_habitual_id.id,
            'transportadora_id': self.vehiculo_id.transportadora_id.id,
            'origen_id': origen.id,
            'destino_id': destino.id,
            'empresa_origen_id': origen.company_id.id,
            'empresa_destino_id': destino.company_id.id,
            'peso_kg': self.kg,
        }
        vals.update(self._flete_enlace())
        return vals

    def _sincronizar_flete(self):
        Flete = self.env['secadora.flete'].sudo()
        for rec in self:
            flete = rec.flete_id.sudo()
            if not rec.pagamos_flete:
                if flete:
                    if flete.trilla_creado and flete.state == 'borrador':
                        rec.flete_id = False
                        flete.unlink()
                    elif flete.trilla_creado and flete.state in ESTADOS_EDITABLES:
                        rec.flete_id = False
                        flete.state = 'cancelado'
                    elif not flete.trilla_creado:
                        flete.write({k: False for k in rec._flete_enlace()})
                        rec.flete_id = False
                    else:
                        raise UserError(
                            'El flete %s ya está %s: no se puede quitar "Pagamos el flete".' % (
                                flete.name, dict(flete._fields['state'].selection)[flete.state].lower()))
                continue
            if not flete:
                existente = rec._flete_existente().sudo()
                if existente:
                    existente.write(rec._flete_enlace())
                    rec.flete_id = existente
                    continue
                if not rec.vehiculo_id or not rec.kg:
                    continue
                vals = rec._flete_vals()
                vals['trilla_creado'] = True
                rec.flete_id = Flete.with_company(rec._flete_empresa()).create(vals)
            elif flete.trilla_creado and flete.state in ESTADOS_EDITABLES:
                vals = rec._flete_vals()
                campos = ('fecha', 'vehiculo_id', 'origen_id', 'destino_id', 'peso_kg',
                          'bultos', 'producto_id', 'tarifa_tipo', 'tarifa_unitaria')
                cambios = {}
                for k in campos:
                    if k not in vals:
                        continue
                    actual = flete[k].id if isinstance(flete[k], models.BaseModel) else flete[k]
                    if actual != (vals[k] or False if isinstance(flete[k], models.BaseModel) else vals[k]):
                        cambios[k] = vals[k]
                if cambios:
                    flete.write(cambios)
                    # Cambió la ruta y la tarifa no es propia del viaje: la del catálogo.
                    if ({'origen_id', 'destino_id'} & set(cambios)) and 'tarifa_unitaria' not in vals:
                        tarifa = Flete._buscar_tarifa(
                            flete.origen_id.id, flete.destino_id.id, flete.producto_id.id)
                        if tarifa:
                            flete.write({'tarifa_id': tarifa.id, 'tarifa_tipo': tarifa.tarifa_tipo,
                                         'tarifa_unitaria': tarifa.tarifa_unitaria})
