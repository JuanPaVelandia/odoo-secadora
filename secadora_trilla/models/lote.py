# -*- coding: utf-8 -*-

from markupsafe import Markup, escape

from odoo import models, fields, api
from odoo.exceptions import UserError


def _fmt(valor, decimales=0):
    """Número con separador de miles colombiano (1.234.567)."""
    texto = f'{valor:,.{decimales}f}'
    return texto.replace(',', '#').replace('.', ',').replace('#', '.')


class TrillaLote(models.Model):
    """Un lote de seco enviado a trillar a Fedearroz y su liquidación."""
    _name = 'secadora.trilla.lote'
    _description = 'Lote de trilla'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'fecha desc, id desc'

    name = fields.Char(
        string='Número', required=True, copy=False, readonly=True,
        index=True, default=lambda self: 'Nuevo')
    fecha = fields.Date(
        string='Fecha de trilla', required=True,
        default=fields.Date.context_today, tracking=True)
    state = fields.Selection([
        ('en_trilla', 'En trilla'),
        ('liquidado', 'Liquidado'),
        ('cerrado', 'Cerrado'),
    ], string='Estado', default='en_trilla', required=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Dueño del arroz', required=True, index=True,
        tracking=True,
        help='Empresa (agricultor) dueña del arroz. Las facturas y el '
             'inventario del lote quedan en esta empresa.')
    currency_id = fields.Many2one(related='company_id.currency_id')
    trilladora_id = fields.Many2one(
        'res.partner', string='Trilladora', tracking=True,
        help='Quien presta el servicio de trilla (Fedearroz).')
    dueno_id = fields.Many2one(
        related='company_id.partner_id', store=True, string='Contacto del dueño')
    cosecha_id = fields.Many2one(
        'account.analytic.account', string='Cosecha', tracking=True,
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha())
    variedad_id = fields.Many2one('secadora.variedad.arroz', string='Variedad')

    # --- Transporte ---
    lugar_trilla_id = fields.Many2one(
        'secadora.lugar', string='Lugar de la trilladora', tracking=True,
        default=lambda self: self._lugar_por_nombre('FEDEARROZ PLANTA PORE'),
        help='Destino del seco y origen de las ventas: con él se busca la tarifa de los fletes.')
    origen_seco_id = fields.Many2one(
        'secadora.lugar', string='Origen del seco',
        default=lambda self: self._lugar_por_nombre('SECADORA LA GRAN COLOMBIA'),
        help='De dónde sale el seco, si el viaje no tiene pesaje.')
    flete_entradas_nuestro = fields.Boolean(
        string='Pagamos el flete del seco', default=True,
        help='Valor inicial de "Pagamos el flete" en los viajes de seco nuevos.')
    flete_ids = fields.One2many('secadora.flete', 'trilla_lote_id', string='Fletes')
    flete_count = fields.Integer(compute='_compute_flete_count')
    total_fletes = fields.Monetary(
        string='Fletes que pagamos', compute='_compute_flete_count',
        help='Suma de los fletes de Transporte enlazados al lote (sin cancelados).')
    notas = fields.Text(string='Notas')

    entrada_ids = fields.One2many('secadora.trilla.entrada', 'lote_id', string='Entradas de seco')
    resultado_ids = fields.One2many('secadora.trilla.resultado', 'lote_id', string='Resultado de trilla')
    asignacion_ids = fields.One2many(
        'secadora.trilla.asignacion', 'lote_id', string='Ventas (PEPS)', readonly=True,
        help='Parte de cada venta que sale de esta trilla, repartida por PEPS.')
    costo_ids = fields.One2many('secadora.trilla.costo', 'lote_id', string='Costos')

    # --- Seco ---
    kg_enviado = fields.Float(
        string='Kg enviados', compute='_compute_seco', store=True, digits=(12, 0),
        help='Suma de los viajes de seco registrados.')
    kg_seco_trilladora = fields.Float(
        string='Kg de seco según trilladora', digits=(12, 0), tracking=True,
        help='Kilos de seco que reporta Fedearroz. Si se deja en cero se usa '
             'la suma de los viajes.')
    kg_seco = fields.Float(
        string='Kg de seco', compute='_compute_seco', store=True, digits=(12, 0),
        help='Base de todos los cálculos: el dato de la trilladora o, si no '
             'lo hay, la suma de los viajes.')
    diferencia_envio = fields.Float(
        string='Diferencia envío vs trilladora', compute='_compute_seco',
        store=True, digits=(12, 0))

    # --- Resultado ---
    kg_resultado = fields.Float(
        string='Kg en subproductos', compute='_compute_totales', store=True, digits=(12, 0))
    diferencia_resultado = fields.Float(
        string='Seco sin repartir', compute='_compute_totales', store=True, digits=(12, 0),
        help='Kg de seco menos la suma de los subproductos. Debe quedar en cero.')
    valor_bruto = fields.Monetary(
        string='Valor de subproductos', compute='_compute_totales', store=True)
    total_costos = fields.Monetary(string='Total costos', compute='_compute_totales', store=True)
    total_neto = fields.Monetary(string='Total neto', compute='_compute_totales', store=True)
    precio_seco = fields.Float(
        string='Precio del seco ($/kg)', compute='_compute_totales', store=True,
        digits=(12, 2), help='Total neto dividido entre los kg de seco.')

    # --- Rendimientos (fracciones; se muestran como %) ---
    pct_rp = fields.Float(string='%RP', compute='_compute_totales', store=True, digits=(12, 6))
    pct_gp = fields.Float(string='%GP', compute='_compute_totales', store=True, digits=(12, 6))
    pct_partido = fields.Float(
        string='%Partido (seco)', compute='_compute_totales', store=True, digits=(12, 6))
    pct_ip = fields.Float(string='%IP', compute='_compute_totales', store=True, digits=(12, 6))

    # --- Negociación por bulto ---
    pct_partido_negociado = fields.Float(
        string='% de partido negociado', default=0.11, digits=(12, 4))
    precio_bulto_negociado = fields.Float(string='Precio por bulto', digits=(12, 0))
    bultos_equivalentes = fields.Float(
        string='Bultos de 50 kg equivalentes', compute='_compute_totales',
        store=True, digits=(12, 0),
        help='Kg de excelso / ((1 − % de partido) × 50).')
    kg_partido_clasificado = fields.Float(
        string='Cristal clasificado total', compute='_compute_totales',
        store=True, digits=(12, 0), help='%Partido (seco) × kg de seco.')

    # --- Ventas (PEPS) ---
    total_ventas = fields.Monetary(
        string='Ventas asignadas', compute='_compute_ventas', store=True)
    kg_vendidos = fields.Float(
        string='Kg vendidos', compute='_compute_ventas', store=True, digits=(12, 0))
    kg_por_vender = fields.Float(
        string='Kg por vender', compute='_compute_ventas', store=True, digits=(12, 0),
        help='Producción del lote que todavía no ha consumido ninguna venta.')
    stock_move_ids = fields.One2many('stock.move', 'trilla_lote_id', string='Movimientos de inventario')
    factura_ids = fields.Many2many(
        'account.move', string='Facturas', compute='_compute_facturas')
    factura_count = fields.Integer(compute='_compute_facturas')
    saldo_html = fields.Html(
        string='Saldos por producto', compute='_compute_saldo_html', sanitize=False)

    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'secadora.trilla.lote') or 'Nuevo'
        lotes = super().create(vals_list)
        for lote in lotes:
            if not lote.resultado_ids:
                lote._cargar_subproductos()
            if not lote.costo_ids:
                lote._cargar_costos_estandar()
        return lotes

    @api.depends('entrada_ids.kg', 'kg_seco_trilladora')
    def _compute_seco(self):
        for rec in self:
            rec.kg_enviado = sum(rec.entrada_ids.mapped('kg'))
            rec.kg_seco = rec.kg_seco_trilladora or rec.kg_enviado
            rec.diferencia_envio = (
                rec.kg_enviado - rec.kg_seco_trilladora
                if rec.kg_seco_trilladora and rec.kg_enviado else 0.0)

    @api.depends('kg_seco', 'pct_partido_negociado',
                 'resultado_ids.kg', 'resultado_ids.valor',
                 'resultado_ids.subproducto_id', 'costo_ids.valor')
    def _compute_totales(self):
        for rec in self:
            res = rec.resultado_ids
            seco = rec.kg_seco
            kg_rp = sum(res.filtered(lambda r: r.subproducto_id.en_rp).mapped('kg'))
            kg_gp = sum(res.filtered(lambda r: r.subproducto_id.en_gp).mapped('kg'))
            kg_ip = sum(res.filtered(lambda r: r.subproducto_id.en_ip).mapped('kg'))
            kg_part = sum(res.filtered(lambda r: r.subproducto_id.en_partido_seco).mapped('kg'))
            excelso = rec._kg_excelso()

            rec.kg_resultado = sum(res.mapped('kg'))
            rec.diferencia_resultado = seco - rec.kg_resultado
            rec.valor_bruto = sum(res.mapped('valor'))
            rec.total_costos = sum(rec.costo_ids.mapped('valor'))
            rec.total_neto = rec.valor_bruto - rec.total_costos
            rec.precio_seco = rec.total_neto / seco if seco else 0.0
            rec.pct_rp = kg_rp / seco if seco else 0.0
            rec.pct_gp = kg_gp / kg_rp if kg_rp else 0.0
            rec.pct_partido = kg_part / seco if seco else 0.0
            rec.pct_ip = kg_ip / seco if seco else 0.0
            divisor = (1 - rec.pct_partido_negociado) * 50
            rec.bultos_equivalentes = excelso / divisor if divisor else 0.0
            rec.kg_partido_clasificado = rec.pct_partido * seco

    def _kg_excelso(self):
        """Kg del subproducto Excelso (base de los bultos equivalentes)."""
        self.ensure_one()
        excelso = self.env.ref('secadora_trilla.subproducto_excelso', raise_if_not_found=False)
        lineas = self.resultado_ids.filtered(lambda r: r.subproducto_id == excelso)
        return sum(lineas.mapped('kg'))

    @api.depends('asignacion_ids.valor', 'asignacion_ids.kg', 'resultado_ids.kg', 'state')
    def _compute_ventas(self):
        for rec in self:
            rec.total_ventas = sum(rec.asignacion_ids.mapped('valor'))
            rec.kg_vendidos = sum(rec.asignacion_ids.mapped('kg'))
            producido = sum(rec.resultado_ids.filtered(
                lambda r: r.subproducto_id.producto_venta_id.product_id).mapped('kg')) \
                if rec._inventario_activo() else 0.0
            rec.kg_por_vender = max(producido - rec.kg_vendidos, 0.0)

    # --- Promedios de venta por producto (de lo asignado por PEPS) -----

    def _ventas_de(self, productos):
        self.ensure_one()
        return self.asignacion_ids.filtered(lambda a: a.producto_id in productos)

    def _promedio_ventas(self, productos, campo):
        """Promedio ponderado por kg de un campo de las ventas asignadas ($/kg)."""
        ventas = self._ventas_de(productos)
        kg = sum(ventas.mapped('kg'))
        if not kg:
            return None
        return sum(ventas.mapped(campo)) / kg

    @api.depends('resultado_ids.kg', 'asignacion_ids.kg', 'asignacion_ids.valor',
                 'asignacion_ids.flete', 'asignacion_ids.producto_id')
    def _compute_saldo_html(self):
        for rec in self:
            productos = rec.resultado_ids.mapped('subproducto_id.producto_venta_id') \
                | rec.asignacion_ids.mapped('producto_id')
            productos = productos.sorted(lambda p: (p.sequence, p.id))
            filas = []
            for prod in productos:
                producido = sum(rec.resultado_ids.filtered(
                    lambda r: r.subproducto_id.producto_venta_id == prod).mapped('kg'))
                ventas = rec._ventas_de(prod)
                vendido = sum(ventas.mapped('kg'))
                saldo = producido - vendido
                precio = rec._promedio_ventas(prod, 'valor')
                flete = rec._promedio_ventas(prod, 'flete')
                bultos = (saldo / prod.peso_empaque) if prod.peso_empaque else None
                estilo_saldo = ' class="text-danger fw-bold"' if saldo < -0.5 else ''
                filas.append(Markup(
                    '<tr><td>{}</td><td style="text-align:right">{}</td><td style="text-align:right">{}</td>'
                    '<td style="text-align:right"{}>{}</td><td style="text-align:right">{}</td>'
                    '<td style="text-align:right">{}</td><td style="text-align:right">{}</td></tr>'
                ).format(
                    escape(prod.name), _fmt(producido), _fmt(vendido),
                    Markup(estilo_saldo), _fmt(saldo),
                    _fmt(bultos) if bultos is not None else '—',
                    _fmt(precio, 2) if precio is not None
                    else Markup('<i>{}</i>').format(_fmt(prod.precio_referencia, 2) + ' ref.'),
                    _fmt(flete, 2) if flete is not None else '—',
                ))
            rec.saldo_html = Markup(
                '<table class="table table-sm o_trilla_saldos"><thead><tr>'
                '<th>Producto</th><th style="text-align:right">Producido (kg)</th>'
                '<th style="text-align:right">Vendido PEPS (kg)</th><th style="text-align:right">Por vender (kg)</th>'
                '<th style="text-align:right">Por vender (bultos)</th><th style="text-align:right">Precio prom. $/kg</th>'
                '<th style="text-align:right">Flete prom. $/kg</th></tr></thead><tbody>{}</tbody></table>'
            ).format(Markup('').join(filas))

    @api.model
    def _lugar_por_nombre(self, nombre):
        return self.env['secadora.lugar'].search([('name', '=ilike', nombre)], limit=1)

    def _compute_flete_count(self):
        for rec in self:
            fletes = rec.sudo().flete_ids.filtered(lambda f: f.state != 'cancelado')
            rec.flete_count = len(fletes)
            rec.total_fletes = sum(fletes.mapped('costo_total'))

    def action_ver_fletes(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Fletes',
            'res_model': 'secadora.flete',
            'view_mode': 'list,form',
            'domain': [('trilla_lote_id', '=', self.id)],
        }

    @api.depends('asignacion_ids.venta_id.factura_id')
    def _compute_facturas(self):
        for rec in self:
            rec.factura_ids = rec.asignacion_ids.mapped('venta_id.factura_id')
            rec.factura_count = len(rec.factura_ids)

    # --- Inventario ----------------------------------------------------

    def _inventario_activo(self):
        self.ensure_one()
        return self.state in ('liquidado', 'cerrado')

    def _sincronizar_inventario(self):
        """Entrada al inventario del dueño de cada subproducto trillado.
        Las ventas salen de ese inventario por su cuenta."""
        Move = self.env['stock.move']
        for rec in self:
            if not rec._inventario_activo():
                continue
            # Excelso y partido entran juntos como un mismo producto: un
            # movimiento por línea de resultado.
            for r in rec.resultado_ids:
                r.stock_move_id = Move._trilla_sincronizar(
                    r.stock_move_id, rec.company_id, r.subproducto_id.producto_venta_id.product_id,
                    r.kg, True, rec.fecha, '%s %s' % (rec.name, r.subproducto_id.name), lote=rec)

    def _anular_inventario(self):
        for rec in self:
            rec.stock_move_ids._trilla_anular()
            rec.resultado_ids.write({'stock_move_id': False})

    def _recalcular_peps(self, companies=None):
        companies = (companies or self.env['res.company']) | self.mapped('company_id')
        self.flush_model()
        self.env['secadora.trilla.resultado'].flush_model()
        self.env['secadora.trilla.asignacion']._recalcular(companies)

    def write(self, vals):
        antes = self.mapped('company_id') if {'company_id', 'fecha', 'state'} & set(vals) else None
        res = super().write(vals)
        if antes is not None:
            self._recalcular_peps(antes)
        return res

    def unlink(self):
        companies = self.mapped('company_id')
        self._anular_inventario()
        res = super().unlink()
        self.env['secadora.trilla.asignacion']._recalcular(companies)
        return res

    # --- Acciones ------------------------------------------------------

    def _cargar_subproductos(self):
        for rec in self:
            existentes = rec.resultado_ids.mapped('subproducto_id')
            nuevos = self.env['secadora.trilla.subproducto'].search([]) - existentes
            self.env['secadora.trilla.resultado'].create([
                {'lote_id': rec.id, 'subproducto_id': s.id} for s in nuevos])

    def _cargar_costos_estandar(self):
        for rec in self:
            existentes = set(rec.costo_ids.mapped('name'))
            vals = []
            for p in self.env['secadora.trilla.costo.plantilla'].search([]):
                if p.name in existentes:
                    continue
                vals.append({
                    'lote_id': rec.id,
                    'name': p.name,
                    'sequence': p.sequence,
                    'base_tipo': p.base_tipo,
                    'subproducto_ids': [(6, 0, p.subproducto_ids.ids)],
                    'tarifa_origen': p.tarifa_origen,
                    'tarifa_manual': p.tarifa_manual,
                    'porcentaje': p.porcentaje,
                })
            self.env['secadora.trilla.costo'].create(vals)

    def action_cargar_subproductos(self):
        self._cargar_subproductos()

    def action_cargar_costos_estandar(self):
        self._cargar_costos_estandar()

    def action_liquidar(self):
        for rec in self:
            if not rec.kg_seco:
                raise UserError('Registre los kg de seco antes de liquidar.')
            if abs(rec.diferencia_resultado) > 1:
                raise UserError(
                    'Los subproductos suman %s kg y el seco es %s kg. Corrija la '
                    'diferencia antes de liquidar.' % (_fmt(rec.kg_resultado), _fmt(rec.kg_seco)))
        self.write({'state': 'liquidado'})
        self._sincronizar_inventario()

    def action_cerrar(self):
        self.write({'state': 'cerrado'})

    def action_reabrir(self):
        """Vuelve a trilla: el inventario del lote se deja en cero y se
        rehace al liquidar de nuevo."""
        self._anular_inventario()
        self.write({'state': 'en_trilla'})

    def action_ver_facturas(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Facturas',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.factura_ids.ids)],
        }

    def action_ver_inventario(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Movimientos de inventario',
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('trilla_lote_id', '=', self.id)],
        }
