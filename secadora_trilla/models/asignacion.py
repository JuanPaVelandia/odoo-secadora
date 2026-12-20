# -*- coding: utf-8 -*-

from odoo import models, fields, api


class TrillaAsignacion(models.Model):
    """Reparto PEPS de las ventas contra las trillas.

    Por dueño y producto, las ventas (en orden de fecha) consumen la
    producción de los lotes liquidados (en orden de fecha de trilla). Lo que
    se venda de más queda sin lote ("pendiente") hasta que se liquide la
    siguiente trilla. Estos registros se rehacen enteros cada vez que cambia
    una venta o un lote: no se editan a mano.
    """
    _name = 'secadora.trilla.asignacion'
    _description = 'Asignación PEPS de venta a trilla'
    _order = 'fecha, venta_id, id'

    company_id = fields.Many2one('res.company', string='Dueño', required=True, index=True)
    lugar_id = fields.Many2one('secadora.lugar', string='Maquila', index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    venta_id = fields.Many2one(
        'secadora.trilla.venta', string='Venta', required=True,
        ondelete='cascade', index=True)
    lote_id = fields.Many2one(
        'secadora.trilla.lote', string='Lote de trilla', ondelete='cascade', index=True,
        help='Vacío: la venta salió de inventario que aún no tiene trilla liquidada.')
    producto_id = fields.Many2one('secadora.trilla.producto', string='Producto', required=True)
    fecha = fields.Date(string='Fecha de venta')
    cliente_id = fields.Many2one(related='venta_id.cliente_id', string='Cliente')
    kg = fields.Float(string='Kg', digits=(12, 2))
    # Proporcionales a la venta: se actualizan solos si cambia el precio o el
    # flete (p. ej. desde Transporte) sin rehacer el reparto.
    precio_kg = fields.Float(
        string='Precio $/kg', digits=(12, 4), compute='_compute_valores', store=True)
    valor = fields.Monetary(string='Valor', compute='_compute_valores', store=True)
    flete = fields.Monetary(string='Flete', compute='_compute_valores', store=True)
    cargue = fields.Monetary(string='Cargue', compute='_compute_valores', store=True)

    @api.depends('kg', 'venta_id.kg', 'venta_id.valor', 'venta_id.flete', 'venta_id.cargue')
    def _compute_valores(self):
        for rec in self:
            v = rec.venta_id
            f = rec.kg / v.kg if v.kg else 0.0
            rec.precio_kg = v.valor / v.kg if v.kg else 0.0
            rec.valor = v.valor * f
            rec.flete = v.flete * f
            rec.cargue = v.cargue * f

    @api.model
    def _recalcular(self, companies, productos=None):
        """Rehace el reparto PEPS de los dueños (y productos) indicados."""
        if not companies:
            return
        Venta = self.env['secadora.trilla.venta'].sudo()
        Resultado = self.env['secadora.trilla.resultado'].sudo()
        Asig = self.sudo()
        for company in companies:
            dominio_v = [('company_id', '=', company.id), ('kg', '>', 0)]
            if productos:
                dominio_v.append(('producto_id', 'in', productos.ids))
            ventas = Venta.search(dominio_v, order='fecha, id')
            dominio_r = [('lote_id.company_id', '=', company.id),
                         ('lote_id.state', 'in', ('liquidado', 'cerrado')),
                         ('kg', '>', 0)]
            if productos:
                dominio_r.append(('subproducto_id.producto_venta_id', 'in', productos.ids))
            resultados = Resultado.search(dominio_r)
            viejas = Asig.search([('company_id', '=', company.id)]
                                 + ([('producto_id', 'in', productos.ids)] if productos else []))
            viejas.unlink()

            # Producción por maquila y producto, en capas ordenadas por fecha de trilla.
            capas = {}
            for r in resultados:
                clave = (r.lote_id.lugar_trilla_id.id, r.subproducto_id.producto_venta_id.id)
                capas.setdefault(clave, {}).setdefault(r.lote_id, 0.0)
                capas[clave][r.lote_id] += r.kg
            colas = {
                clave: sorted(([lote, kg] for lote, kg in por_lote.items()),
                                key=lambda c: (c[0].fecha, c[0].id))
                for clave, por_lote in capas.items()
            }

            vals = []
            for venta in ventas:
                cola = colas.get((venta.origen_id.id, venta.producto_id.id), [])
                restante = venta.kg
                while restante > 0.0001:
                    while cola and cola[0][1] <= 0.0001:
                        cola.pop(0)
                    if cola:
                        lote = cola[0][0]
                        kg = min(restante, cola[0][1])
                        cola[0][1] -= kg
                    else:
                        lote, kg = False, restante
                    vals.append({
                        'company_id': company.id,
                        'venta_id': venta.id,
                        'lugar_id': venta.origen_id.id,
                        'lote_id': lote.id if lote else False,
                        'producto_id': venta.producto_id.id,
                        'fecha': venta.fecha,
                        'kg': kg,
                    })
                    restante -= kg
            Asig.create(vals)
