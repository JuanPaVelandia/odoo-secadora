# -*- coding: utf-8 -*-
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from markupsafe import Markup, escape

from odoo import api, fields, models

from .flujo_caja_linea import TIPOS

INGRESOS = ('cobrar', 'manual_ingreso')
EGRESOS = ('pagar', 'deuda_capital', 'deuda_interes', 'deuda_otros', 'manual_egreso')
MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']


class FlujoCaja(models.TransientModel):
    _name = 'secadora.flujo.caja'
    _description = 'Flujo de caja proyectado'

    company_ids = fields.Many2many(
        'res.company', string='Empresas',
        default=lambda self: self.env.companies,
        domain=lambda self: [('id', 'in', self.env.user.company_ids.ids)])
    periodicidad = fields.Selection(
        [('semana', 'Por semana'), ('mes', 'Por mes')],
        string='Periodos', required=True, default='mes')
    periodos = fields.Integer('Cuántos periodos', default=12)
    incluir_vencido = fields.Boolean(
        'Sumar lo vencido al primer periodo',
        help='Lo que ya venció (por cobrar, por pagar y cuotas) se muestra '
             'siempre en su columna. Si se marca, además entra al saldo del '
             'primer periodo, como si se cobrara y pagara ya.')
    html = fields.Html(compute='_compute_html', sanitize=False)

    @api.depends('company_ids', 'periodicidad', 'periodos', 'incluir_vencido')
    def _compute_html(self):
        for flujo in self:
            flujo.html = flujo._render()

    @api.depends('periodicidad')
    def _compute_display_name(self):
        for flujo in self:
            flujo.display_name = 'Flujo de caja proyectado'

    # ── Periodos ──────────────────────────────────────────────────────
    def _periodos(self):
        """[(inicio, fin, etiqueta)] desde hoy; el primero arranca hoy."""
        hoy = fields.Date.context_today(self)
        n = max(1, min(self.periodos or 1, 60))
        res, ini = [], hoy
        for _i in range(n):
            if self.periodicidad == 'mes':
                fin = ini + relativedelta(day=31)
                etiqueta = '%s %s' % (MESES[ini.month - 1], ini.year)
            else:
                fin = ini + timedelta(days=6 - ini.weekday())
                etiqueta = '%d %s – %d %s' % (ini.day, MESES[ini.month - 1], fin.day, MESES[fin.month - 1])
            res.append((ini, fin, etiqueta))
            ini = fin + timedelta(days=1)
        return res

    # ── Saldo inicial ─────────────────────────────────────────────────
    def _saldos_iniciales(self, companies):
        """{company: [(diario, saldo, origen)]}. Por cada banco o caja se
        toma el saldo real digitado más reciente; si no hay, el saldo de su
        cuenta en la contabilidad."""
        hoy = fields.Date.context_today(self)
        Saldo = self.env['secadora.flujo.caja.saldo']
        res = {}
        for company in companies:
            filas, cuentas_vistas = [], set()
            diarios = self.env['account.journal'].search([
                ('company_id', '=', company.id), ('type', 'in', ('bank', 'cash'))])
            for diario in diarios:
                manual = Saldo.search([('journal_id', '=', diario.id), ('fecha', '<=', hoy)], limit=1)
                if manual:
                    cuentas_vistas.add(diario.default_account_id.id)
                    filas.append((diario.display_name, manual.saldo,
                                  'Saldo real del %s' % manual.fecha.strftime('%d/%m/%Y')))
            for diario in diarios:
                cuenta = diario.default_account_id
                if not cuenta or cuenta.id in cuentas_vistas:
                    continue
                cuentas_vistas.add(cuenta.id)
                grupos = self.env['account.move.line']._read_group(
                    [('account_id', '=', cuenta.id), ('company_id', '=', company.id),
                     ('parent_state', '=', 'posted'), ('date', '<=', hoy)],
                    [], ['balance:sum'])
                saldo = grupos[0][0] or 0.0
                if saldo:
                    filas.append((diario.display_name, saldo, 'Contabilidad'))
            res[company] = filas
        return res

    # ── Tabla ─────────────────────────────────────────────────────────
    @staticmethod
    def _fmt(valor, cero=''):
        if not valor or abs(valor) < 0.5:
            return cero
        txt = '{:,.0f}'.format(abs(valor)).replace(',', '.')
        if valor < 0:
            return Markup('<span class="text-danger">(%s)</span>') % txt
        return txt

    def _tabla(self, titulo, periodos, datos, saldo_inicial):
        """datos: {tipo: [vencido, p1..pn, despues]}"""
        n = len(periodos)
        fmt = self._fmt
        celdas = lambda vals, clase='': Markup('').join(
            Markup('<td class="text-end %s">%s</td>') % (clase, v) for v in vals)
        cero = [0.0] * (n + 2)
        tot_in = [sum(datos.get(t, cero)[i] for t in INGRESOS) for i in range(n + 2)]
        tot_eg = [sum(datos.get(t, cero)[i] for t in EGRESOS) for i in range(n + 2)]
        neto = [a + b for a, b in zip(tot_in, tot_eg)]
        ini, fin, saldo = [], [], saldo_inicial
        if self.incluir_vencido:
            saldo += neto[0]
        for i in range(1, n + 1):
            ini.append(saldo)
            saldo += neto[i]
            fin.append(saldo)

        cab = Markup('<th>%s</th><th class="text-end">Vencido</th>') % escape(titulo)
        cab += Markup('').join(Markup('<th class="text-end text-nowrap">%s</th>') % p[2] for p in periodos)
        cab += Markup('<th class="text-end">Después</th>')
        filas = [Markup('<tr class="fw-bold"><td>Saldo inicial</td><td></td>%s<td></td></tr>')
                 % celdas([fmt(v, '0') for v in ini])]
        nombres = dict(TIPOS)
        for grupo, tipos, total in (('Entradas', INGRESOS, tot_in), ('Salidas', EGRESOS, tot_eg)):
            filas.append(Markup('<tr class="table-light fw-bold"><td>%s</td>%s</tr>')
                         % (grupo, celdas([fmt(v) for v in total])))
            for tipo in tipos:
                if any(datos.get(tipo, cero)):
                    filas.append(Markup('<tr><td class="ps-4">%s</td>%s</tr>')
                                 % (nombres[tipo], celdas([fmt(v) for v in datos[tipo]])))
        filas.append(Markup('<tr class="fw-bold"><td>Flujo neto del periodo</td>%s</tr>')
                     % celdas([fmt(v, '0') for v in neto]))
        filas.append(Markup('<tr class="fw-bold table-active"><td>Saldo final</td><td></td>%s<td></td></tr>')
                     % celdas([fmt(v, '0') for v in fin]))
        return Markup(
            '<div class="table-responsive mb-4"><table class="table table-sm table-bordered">'
            '<thead class="table-dark"><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
        ) % (cab, Markup('').join(filas))

    def _render(self):
        self.ensure_one()
        companies = (self.company_ids & self.env.user.company_ids) or self.env.company
        periodos = self._periodos()
        n = len(periodos)
        hoy, fin_total = periodos[0][0], periodos[-1][1]

        def columna(fecha):
            if fecha < hoy:
                return 0
            if fecha > fin_total:
                return n + 1
            for i, (_ini, fin, _et) in enumerate(periodos):
                if fecha <= fin:
                    return i + 1

        datos = {c: {} for c in companies}
        grupos = self.env['secadora.flujo.caja.linea']._read_group(
            [('company_id', 'in', companies.ids)],
            ['company_id', 'tipo', 'fecha:day'], ['monto:sum'])
        for company, tipo, fecha, monto in grupos:
            if not fecha:
                continue
            fila = datos[company].setdefault(tipo, [0.0] * (n + 2))
            fila[columna(fecha)] += monto

        saldos = self._saldos_iniciales(companies)
        partes = []
        if len(companies) > 1:
            total = {}
            for company in companies:
                for tipo, fila in datos[company].items():
                    acum = total.setdefault(tipo, [0.0] * (n + 2))
                    for i, v in enumerate(fila):
                        acum[i] += v
            partes.append(self._tabla(
                'Todas las empresas', periodos, total,
                sum(s for filas in saldos.values() for _d, s, _o in filas)))
        for company in companies:
            partes.append(self._tabla(
                company.name, periodos, datos[company], sum(s for _d, s, _o in saldos[company])))

        filas_saldo = Markup('').join(
            Markup('<tr><td>%s</td><td>%s</td><td class="text-end">%s</td><td>%s</td></tr>')
            % (escape(company.name), escape(diario), self._fmt(saldo, '0'), origen)
            for company in companies for diario, saldo, origen in saldos[company])
        partes.append(Markup(
            '<h5>De dónde sale el saldo inicial</h5>'
            '<table class="table table-sm table-bordered w-auto"><thead><tr><th>Empresa</th><th>Banco o caja</th>'
            '<th class="text-end">Saldo</th><th>Origen</th></tr></thead><tbody>%s</tbody></table>'
            '<p class="text-muted small">"Contabilidad" es el saldo de la cuenta del banco en los libros. '
            'Si no coincide con el banco, digite el saldo real en Flujo de caja &gt; Saldos reales de bancos.</p>'
        ) % (filas_saldo or Markup('<tr><td colspan="4" class="text-muted">Sin saldos en bancos ni caja.</td></tr>')))
        return Markup('').join(partes)

    # ── Botones ───────────────────────────────────────────────────────
    def action_detalle(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('secadora_flujo_caja.action_flujo_caja_linea')
        action['domain'] = [('company_id', 'in', self.company_ids.ids)]
        return action
