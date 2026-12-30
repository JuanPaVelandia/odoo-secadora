# -*- coding: utf-8 -*-

from datetime import timedelta

from odoo import models, fields, api
from odoo.exceptions import UserError


class ProduccionLoteWizard(models.TransientModel):
    _name = 'secadora.produccion.lote.wizard'
    _description = 'Imprimir Producción por Finca y Lote'

    finca_id = fields.Many2one(
        'secadora.lugar',
        string='Finca',
        domain=[('tipo', '=', 'finca')],
        help='Vacío = todas las fincas',
    )
    lote_ids = fields.Many2many(
        'secadora.lote',
        string='Lotes',
        domain="[('finca_id', '=?', finca_id)]",
        help='Vacío = todos los lotes de la finca',
    )
    cosecha_ids = fields.Many2many(
        'account.analytic.account',
        string='Cosechas',
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha(),
        help='Vacío = todas. Cada lote sale una vez por cosecha, con las '
             'hectáreas sembradas en esa cosecha.',
    )
    fecha_desde = fields.Date(string='Desde')
    fecha_hasta = fields.Date(string='Hasta')
    incluir_detalle = fields.Boolean(
        string='Incluir detalle de mulas',
        default=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        default=lambda self: self.env.company,
        help='Vacío = todas las empresas',
    )
    mensaje = fields.Text(
        string='Mensaje',
        compute='_compute_mensaje',
        readonly=False,
        help='Se puede retocar antes de copiarlo; no se guarda.',
    )

    @api.model
    def default_get(self, fields_list):
        """Al abrir el mensaje de un lote se propone la cosecha de su última
        mula, que es la que se quiere contar."""
        res = super().default_get(fields_list)
        lote_id = self.env.context.get('mensaje_lote_id')
        if lote_id:
            res['lote_ids'] = [(6, 0, [lote_id])]
            ultima = self.env['secadora.produccion.lote.report'].search(
                [('lote_id', '=', lote_id), ('cosecha_id', '!=', False)],
                order='fecha desc, id desc', limit=1)
            if ultima:
                res['cosecha_ids'] = [(6, 0, ultima.cosecha_id.ids)]
        return res

    @api.depends('finca_id', 'lote_ids', 'cosecha_ids', 'fecha_desde',
                 'fecha_hasta', 'company_id')
    def _compute_mensaje(self):
        for rec in self:
            # Sin lote no se arma: serían todos los lotes de todas las fincas
            grupos = rec._get_grupos() if rec.lote_ids else []
            rec.mensaje = '\n\n'.join(
                rec._mensaje_grupo(g) for g in grupos) or False

    @staticmethod
    def _numero(valor, decimales=0):
        """1234567.8 → 1.234.567,8 (los asteriscos son negrilla en WhatsApp)."""
        texto = '{:,.{d}f}'.format(valor, d=decimales)
        return texto.translate(str.maketrans(',.', '.,'))

    def _mensaje_grupo(self, g):
        """Texto de WhatsApp de un grupo de _get_grupos(). Lo que no se midió
        no sale, salvo el grano partido, que siempre se quiere ver."""
        num = self._numero
        lineas = [
            '*PRODUCCIÓN DE ARROZ*',
            '*%s - Lote %s*' % (g['finca'].name, g['lote'].name),
            '',
        ]
        if g['cosecha']:
            lineas.append('Cosecha: %s' % g['cosecha'].name)
        if g['variedades']:
            lineas.append('Variedad: %s' % g['variedades'])
        if g['hectareas']:
            lineas.append('Hectáreas: %s' % ('%g' % round(g['hectareas'], 2)).replace('.', ','))
        lineas += [
            'Corta: %s al %s' % (
                g['fecha_inicio_corta'].strftime('%d/%m/%Y'),
                g['fecha_fin_corta'].strftime('%d/%m/%Y')),
            'Mulas: %s' % g['num_mulas'],
            '',
            '*Total: %s kg*' % num(g['total_kg']),
        ]
        if g['hectareas']:
            lineas += [
                '*Rendimiento: %s bultos/ha*' % num(g['bultos_ha'], 1),
                'Corregido a humedad 22%%: %s bultos/ha' % num(
                    g['bultos_ha_corregido'], 1),
            ]
        calidad = [
            '%s: %s%%' % (nombre, num(g[campo], 1))
            for nombre, campo in (
                ('Humedad', 'humedad'),
                ('Impurezas', 'impurezas'))
            if g[campo]
        ]
        calidad.append('Grano partido: %s' % (
            num(g['grano_partido'], 1) + '%' if g['grano_partido'] else 'sin medir'))
        lineas += [''] + calidad
        return '\n'.join(lineas)

    @api.onchange('finca_id')
    def _onchange_finca_id(self):
        if self.finca_id:
            self.lote_ids = self.lote_ids.filtered(
                lambda l: l.finca_id == self.finca_id)

    def _get_domain(self):
        domain = []
        if self.finca_id:
            domain.append(('finca_id', '=', self.finca_id.id))
        if self.lote_ids:
            domain.append(('lote_id', 'in', self.lote_ids.ids))
        if self.cosecha_ids:
            domain.append(('cosecha_id', 'in', self.cosecha_ids.ids))
        if self.fecha_desde:
            domain.append(('fecha', '>=', self.fecha_desde))
        if self.fecha_hasta:
            domain.append(('fecha', '<=', self.fecha_hasta))
        if self.company_id:
            domain.append(('company_id', '=', self.company_id.id))
        return domain

    def _get_grupos(self):
        """Agrupa las filas del reporte por (finca, lote, cosecha) y calcula
        totales, fechas de corta y promedios ponderados por peso. El lote es
        el mismo todos los años; lo sembrado cambia con la cosecha.

        Regla del negocio: la corta empieza un día antes de la primera mula
        y termina un día antes de la última (el arroz cortado hoy se lleva a
        la secadora al día siguiente).

        Ponderados: sum(métrica × peso) / sum(peso) SOLO sobre filas con la
        métrica medida (la vista SQL ya convierte los 0 en NULL/False).
        """
        self.ensure_one()
        rows = self.env['secadora.produccion.lote.report'].search(
            self._get_domain(), order='finca_id, lote_id, fecha')

        grupos = {}
        for row in rows:
            clave = (row.finca_id.id, row.lote_id.id, row.cosecha_id.id)
            grupos.setdefault(clave, self.env['secadora.produccion.lote.report'])
            grupos[clave] |= row

        resultado = []
        for grupo in grupos.values():
            fechas = grupo.mapped('fecha')
            total_kg = sum(grupo.mapped('peso_kg'))
            total_kg_corregido = sum(grupo.mapped('peso_kg_corregido'))
            lote, cosecha = grupo[0].lote_id, grupo[0].cosecha_id
            hectareas = lote._hectareas_en(cosecha) if lote else 0.0
            resultado.append({
                'finca': grupo[0].finca_id,
                'lote': lote,  # vacío = pesajes viejos sin lote
                'cosecha': cosecha,  # vacío = fecha sin cosecha creada
                'fecha_inicio_corta': min(fechas) - timedelta(days=1),
                'fecha_fin_corta': max(fechas) - timedelta(days=1),
                'total_kg': total_kg,
                'total_kg_corregido': total_kg_corregido,
                'hectareas': hectareas,
                'produccion_ha': total_kg / hectareas if hectareas else False,
                'produccion_ha_corregida': total_kg_corregido / hectareas if hectareas else False,
                'bultos_ha': total_kg / 62.5 / hectareas if hectareas else False,
                'bultos_ha_corregido': total_kg_corregido / 62.5 / hectareas if hectareas else False,
                'total_bultos': sum(grupo.mapped('bultos')),
                'num_mulas': len(set(grupo.mapped('pesaje_id').ids)),
                'agricultores': ', '.join(sorted(set(
                    grupo.mapped('tercero_id.name')))),
                'variedades': ', '.join(sorted(set(
                    grupo.mapped('variedad_id.name')))),
                'humedad': self._ponderado(grupo, 'humedad'),
                'impurezas': self._ponderado(grupo, 'impurezas'),
                'grano_partido': self._ponderado(grupo, 'grano_partido'),
                'temperatura': self._ponderado(grupo, 'temperatura'),
                'detalle': grupo.sorted('fecha') if self.incluir_detalle else [],
            })

        resultado.sort(key=lambda g: (
            g['finca'].name or '', g['lote'].name or '', g['cosecha'].name or ''))
        return resultado

    @staticmethod
    def _ponderado(grupo, campo):
        """Promedio ponderado por peso, solo sobre filas con la métrica medida.
        Retorna False si ninguna fila la tiene (el QWeb imprime N/D)."""
        filas = [r for r in grupo if r[campo] and r.peso_kg > 0]
        total_peso = sum(r.peso_kg for r in filas)
        if not total_peso:
            return False
        return sum(r[campo] * r.peso_kg for r in filas) / total_peso

    def action_imprimir(self):
        self.ensure_one()
        if not self.env['secadora.produccion.lote.report'].search_count(
                self._get_domain()):
            raise UserError(
                'No hay entradas de arroz que cumplan los filtros. '
                'Verifica la finca, los lotes y el rango de fechas.')
        return self.env.ref(
            'secadora_calidad.action_report_produccion_lote'
        ).report_action(self)
