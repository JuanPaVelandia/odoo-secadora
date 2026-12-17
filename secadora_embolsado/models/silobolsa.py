# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError


class Silobolsa(models.Model):
    _name = 'secadora.silobolsa'
    _description = 'Silobolsa de Arroz'
    _inherit = ['mail.thread']
    _order = 'id desc'

    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    name = fields.Char(
        string='Referencia',
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: 'Nuevo',
    )
    state = fields.Selection([
        ('abierto', 'Abierto'),
        ('cerrado', 'Cerrado'),
        ('vaciado', 'Vacía'),
    ], string='Estado', default='abierto', required=True, tracking=True, index=True)
    ubicacion = fields.Char(
        string='Ubicación',
        help='Dónde está tendida la silobolsa (patio, lote, etc.)',
    )
    variedad_id = fields.Many2one(
        'secadora.variedad.arroz',
        string='Variedad',
        index=True,
    )

    # --- Ubicación en el layout del patio (mapa de desembolsado) ---
    bloque_layout = fields.Selection([
        ('p2b', 'Patio 2 Bloque B'),
        ('p1b', 'Patio 1 Bloque B'),
        ('p2a', 'Patio 2 Bloque A'),
        ('p1a', 'Patio 1 Bloque A'),
    ], string='Patio / Bloque', index=True,
        help='Dónde está la silobolsa en el layout del patio. Vacío: no sale '
             'en el mapa (queda en "Sin ubicar").')
    orden_layout = fields.Integer(
        string='Orden en el Bloque',
        help='Posición de izquierda a derecha dentro del bloque (la de más a '
             'la izquierda es la primera que se embolsó).',
    )
    custodia = fields.Selection([
        ('titulos', 'Custodiada por títulos'),
        ('excedente', 'Excedente / garantía'),
    ], string='Custodia', index=True)
    sentido_desembolsado = fields.Selection([
        ('desde_final', 'Desde el final (lo normal)'),
        ('desde_inicio', 'Desde el inicio'),
    ], string='Sentido del Desembolsado', default='desde_final', required=True,
        help='Desde el final: se saca primero lo último que se embolsó (de '
             'arriba hacia abajo en el layout). Desde el inicio: al revés.')

    viaje_ids = fields.One2many(
        'secadora.embolsado.viaje',
        'silobolsa_id',
        string='Viajes',
    )
    peso_total_kg = fields.Float(
        string='Peso Total (Kg)',
        digits=(12, 2),
        compute='_compute_totales_viajes',
        store=True,
    )
    cantidad_viajes = fields.Integer(
        string='Viajes Confirmados',
        compute='_compute_totales_viajes',
        store=True,
    )
    fecha_inicio = fields.Datetime(
        string='Inicio de Embolsado',
        compute='_compute_totales_viajes',
        store=True,
        help='Fecha del primer viaje confirmado.',
    )
    fecha_fin_embolsado = fields.Datetime(
        string='Fin de Embolsado',
        compute='_compute_totales_viajes',
        store=True,
        help='Fecha del último viaje confirmado.',
    )
    fecha_cierre = fields.Datetime(string='Fecha de Cierre', readonly=True)

    # --- Desembolsado ---
    # Lo que sale se pesa en los pesajes de salida (líneas "Origen del arroz").
    # No tiene por qué coincidir con lo embolsado: se llevan las dos cifras y la
    # diferencia queda en firme cuando la silobolsa se marca vacía.
    desembolsado_linea_ids = fields.One2many(
        'secadora.pesaje.origen.arroz',
        'silobolsa_id',
        string='Salidas (Desembolsado)',
    )
    desembolsado_kg = fields.Float(
        string='Desembolsado (Kg)',
        digits=(12, 2),
        compute='_compute_desembolsado',
        store=True,
        help='Suma de lo que salió de esta silobolsa en pesajes de salida completados.',
    )
    cantidad_salidas = fields.Integer(
        string='Pesajes de Salida',
        compute='_compute_desembolsado',
        store=True,
    )
    fecha_inicio_desembolsado = fields.Datetime(
        string='Inicio de Desembolsado',
        compute='_compute_desembolsado',
        store=True,
    )
    fecha_vaciado = fields.Datetime(
        string='Fecha de Vaciado',
        readonly=True,
        copy=False,
        tracking=True,
    )
    saldo_kg = fields.Float(
        string='Saldo (Kg)',
        digits=(12, 2),
        compute='_compute_saldo',
        store=True,
        help='Embolsado menos desembolsado. Una silobolsa vacía tiene saldo '
             'cero aunque las dos cifras no coincidan.',
    )
    diferencia_kg = fields.Float(
        string='Diferencia (Kg)',
        digits=(12, 2),
        compute='_compute_saldo',
        store=True,
        help='Desembolsado menos embolsado. Negativa: salió menos de lo que '
             'entró (merma). Positiva: salió más. Es definitiva cuando la '
             'silobolsa está vacía.',
    )
    diferencia_pct = fields.Float(
        string='Diferencia (%)',
        digits=(6, 2),
        compute='_compute_saldo',
        store=True,
    )
    sitios_origen = fields.Char(
        string='Contenedores Origen',
        compute='_compute_sitios_origen',
    )
    stock_move_id = fields.Many2one(
        'stock.move',
        string='Consumo de Silobolsa',
        readonly=True,
        copy=False,
        help='Movimiento que consume 1 silobolsa del inventario.',
    )
    analisis_lab_ids = fields.One2many(
        'secadora.analisis.lab',
        'silobolsa_id',
        string='Análisis de Laboratorio',
    )
    analisis_count = fields.Integer(
        string='Nº Análisis',
        compute='_compute_analisis',
    )
    humedad_ultima = fields.Float(
        string='Humedad Última (%)',
        digits=(5, 2),
        compute='_compute_analisis',
        help='Humedad del análisis confirmado más reciente de esta silobolsa.',
    )
    notas = fields.Text(string='Notas')
    active = fields.Boolean(string='Activo', default=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code('secadora.silobolsa') or 'Nuevo'
        return super().create(vals_list)

    def unlink(self):
        for rec in self:
            if rec.stock_move_id or any(v.state == 'confirmado' for v in rec.viaje_ids):
                raise UserError(
                    'No se puede eliminar la silobolsa %s: ya tiene viajes confirmados '
                    'o consumo de inventario. Ciérrela o archívela.' % rec.name
                )
        return super().unlink()

    @api.depends('viaje_ids.state', 'viaje_ids.peso_neto_kg', 'viaje_ids.fecha')
    def _compute_totales_viajes(self):
        for rec in self:
            confirmados = rec.viaje_ids.filtered(lambda v: v.state == 'confirmado')
            rec.peso_total_kg = sum(confirmados.mapped('peso_neto_kg'))
            rec.cantidad_viajes = len(confirmados)
            fechas = [f for f in confirmados.mapped('fecha') if f]
            rec.fecha_inicio = min(fechas) if fechas else False
            rec.fecha_fin_embolsado = max(fechas) if fechas else False

    @api.depends('desembolsado_linea_ids.peso_kg',
                 'desembolsado_linea_ids.pesaje_state',
                 'desembolsado_linea_ids.fecha')
    def _compute_desembolsado(self):
        for rec in self:
            salidas = rec.desembolsado_linea_ids.filtered(
                lambda l: l.pesaje_state == 'completado')
            rec.desembolsado_kg = sum(salidas.mapped('peso_kg'))
            rec.cantidad_salidas = len(salidas)
            fechas = [f for f in salidas.mapped('fecha') if f]
            rec.fecha_inicio_desembolsado = min(fechas) if fechas else False

    @api.depends('peso_total_kg', 'desembolsado_kg', 'state')
    def _compute_saldo(self):
        for rec in self:
            diferencia = rec.desembolsado_kg - rec.peso_total_kg
            rec.diferencia_kg = diferencia
            rec.diferencia_pct = (
                diferencia / rec.peso_total_kg * 100.0 if rec.peso_total_kg else 0.0)
            rec.saldo_kg = 0.0 if rec.state == 'vaciado' else -diferencia

    @api.depends('viaje_ids.sitio_id', 'viaje_ids.state')
    def _compute_sitios_origen(self):
        for rec in self:
            sitios = rec.viaje_ids.filtered(
                lambda v: v.state == 'confirmado'
            ).mapped('sitio_id.name')
            rec.sitios_origen = ', '.join(dict.fromkeys(sitios))

    @api.depends('analisis_lab_ids.state', 'analisis_lab_ids.humedad', 'analisis_lab_ids.fecha_hora')
    def _compute_analisis(self):
        for rec in self:
            rec.analisis_count = len(rec.analisis_lab_ids)
            confirmados = rec.analisis_lab_ids.filtered(lambda a: a.state == 'confirmado')
            ultimo = confirmados.sorted(key=lambda a: (a.fecha_hora or fields.Datetime.now(), a.id))
            rec.humedad_ultima = ultimo[-1].humedad if ultimo else 0.0

    def _crear_consumo_silobolsa(self):
        """Consume 1 silobolsa del inventario (al confirmar el primer viaje)."""
        self.ensure_one()
        if self.stock_move_id:
            return

        producto = self.env['product.product'].search([('name', '=', 'Silobolsa')], limit=1)
        if not producto:
            raise UserError('No se encontró el producto "Silobolsa". Reinstale el módulo de embolsado.')

        location_stock = self.env.ref('stock.stock_location_stock', raise_if_not_found=False)
        location_production = self.env['stock.location']._get_produccion_secadora(self.company_id)
        if not location_stock or not location_production:
            raise UserError('No se encontraron las ubicaciones de inventario necesarias.')

        move = self.env['stock.move'].create({
            'description_picking': f'Consumo silobolsa - {self.name}',
            'product_id': producto.id,
            'product_uom_qty': 1,
            'product_uom': producto.uom_id.id,
            'location_id': location_stock.id,
            'location_dest_id': location_production.id,
            'origin': self.name,
        })
        move._action_confirm()
        move._action_assign()
        move._action_done()

        self.stock_move_id = move.id

    def action_cerrar(self):
        for rec in self:
            if rec.state != 'abierto':
                raise UserError('Solo se pueden cerrar silobolsas abiertas.')
            if any(v.state == 'borrador' for v in rec.viaje_ids):
                raise UserError(
                    'La silobolsa %s tiene viajes en borrador. '
                    'Confírmelos o elimínelos antes de cerrar.' % rec.name
                )
            rec.write({'state': 'cerrado', 'fecha_cierre': fields.Datetime.now()})

    def action_reabrir(self):
        if not self.env.user.has_group('secadora_embolsado.group_embolsado_admin'):
            raise UserError('Solo un administrador de embolsado puede reabrir una silobolsa.')
        for rec in self:
            if rec.state != 'cerrado':
                raise UserError('Solo se pueden reabrir silobolsas cerradas.')
            rec.write({'state': 'abierto', 'fecha_cierre': False})

    def _marcar_vacia(self, fecha=None, motivo=None):
        """Pasa la silobolsa a Vacía y deja constancia de la diferencia."""
        for rec in self:
            if rec.state == 'vaciado':
                continue
            rec.write({
                'state': 'vaciado',
                'fecha_vaciado': fecha or fields.Datetime.now(),
                'fecha_cierre': rec.fecha_cierre or fecha or fields.Datetime.now(),
            })
            rec.message_post(body=(
                '%s. Embolsado: %.0f kg · Desembolsado: %.0f kg · '
                'Diferencia: %+.0f kg (%+.2f%%).'
            ) % (motivo or 'Silobolsa marcada vacía', rec.peso_total_kg,
                 rec.desembolsado_kg, rec.diferencia_kg, rec.diferencia_pct))

    def action_marcar_vacia(self):
        for rec in self:
            if rec.state == 'vaciado':
                raise UserError('La silobolsa %s ya está vacía.' % rec.name)
            if any(v.state == 'borrador' for v in rec.viaje_ids):
                raise UserError(
                    'La silobolsa %s tiene viajes de embolsado en borrador. '
                    'Confírmelos o elimínelos antes de marcarla vacía.' % rec.name
                )
            pendientes = rec.desembolsado_linea_ids.filtered(
                lambda l: l.pesaje_state in ('borrador', 'en_transito'))
            if pendientes:
                raise UserError(
                    'La silobolsa %s tiene pesajes de salida sin terminar (%s). '
                    'Complételos antes de marcarla vacía.' % (
                        rec.name, ', '.join(pendientes.mapped('pesaje_id.name')))
                )
        self._marcar_vacia()

    def action_deshacer_vaciado(self):
        if not self.env.user.has_group('secadora_embolsado.group_embolsado_admin'):
            raise UserError('Solo un administrador de embolsado puede deshacer el vaciado.')
        for rec in self:
            if rec.state != 'vaciado':
                raise UserError('La silobolsa %s no está vacía.' % rec.name)
            rec.write({'state': 'cerrado', 'fecha_vaciado': False})

    def action_ver_salidas(self):
        self.ensure_one()
        return {
            'name': 'Salidas de %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'secadora.pesaje.origen.arroz',
            'view_mode': 'list',
            'views': [(False, 'list')],
            'domain': [('silobolsa_id', '=', self.id)],
        }

    def action_registrar_viaje(self):
        self.ensure_one()
        return {
            'name': 'Registrar Viaje de Embolsado',
            'type': 'ir.actions.act_window',
            'res_model': 'secadora.registrar.viaje.wizard',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {'default_silobolsa_id': self.id},
        }

    def action_ver_analisis(self):
        self.ensure_one()
        return {
            'name': 'Análisis de %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'secadora.analisis.lab',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('silobolsa_id', '=', self.id)],
            'context': {'default_silobolsa_id': self.id},
        }

    def action_nuevo_analisis(self):
        self.ensure_one()
        return {
            'name': 'Nuevo Análisis de Silobolsa',
            'type': 'ir.actions.act_window',
            'res_model': 'secadora.analisis.lab',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {
                'default_silobolsa_id': self.id,
                'default_variedad_id': self.variedad_id.id or False,
            },
        }
