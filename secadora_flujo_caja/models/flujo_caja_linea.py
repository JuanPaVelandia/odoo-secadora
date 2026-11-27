# -*- coding: utf-8 -*-
from odoo import fields, models, tools

TIPOS = [
    ('cobrar', 'Cuentas por cobrar'),
    ('manual_ingreso', 'Otros ingresos previstos'),
    ('pagar', 'Proveedores y cuentas por pagar'),
    ('deuda_capital', 'Deudas: capital'),
    ('deuda_interes', 'Deudas: intereses'),
    ('deuda_otros', 'Deudas: seguros y otros'),
    ('manual_egreso', 'Otros egresos previstos'),
]


class FlujoCajaLinea(models.Model):
    """Una fila por cada entrada o salida de caja esperada. Es una vista de
    base de datos: no guarda nada, lee de las facturas abiertas, de las
    cuotas de deudas sin pagar y de los movimientos previstos."""
    _name = 'secadora.flujo.caja.linea'
    _description = 'Movimiento del flujo de caja proyectado'
    _auto = False
    _order = 'fecha, id'

    name = fields.Char('Concepto', readonly=True)
    fecha = fields.Date('Fecha', readonly=True)
    company_id = fields.Many2one('res.company', string='Empresa', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    tipo = fields.Selection(TIPOS, string='Tipo', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Tercero', readonly=True)
    monto = fields.Monetary('Valor', readonly=True, help='Positivo entra, negativo sale.')
    move_id = fields.Many2one('account.move', string='Factura', readonly=True)
    loan_id = fields.Many2one('account.loan', string='Deuda', readonly=True)
    vencido = fields.Boolean('Vencido', compute='_compute_vencido', search='_search_vencido')

    def _compute_vencido(self):
        hoy = fields.Date.context_today(self)
        for linea in self:
            linea.vencido = bool(linea.fecha and linea.fecha < hoy)

    def _search_vencido(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise NotImplementedError
        hoy = fields.Date.context_today(self)
        return [('fecha', '<' if (operator == '=') == value else '>=', hoy)]

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW secadora_flujo_caja_linea AS
            SELECT row_number() OVER () AS id, t.*
            FROM (
                -- Facturas y demás partidas abiertas por cobrar y por pagar
                SELECT COALESCE(NULLIF(m.name, '/'), l.name) AS name,
                       COALESCE(l.date_maturity, l.date) AS fecha,
                       l.company_id, c.currency_id,
                       CASE a.account_type WHEN 'asset_receivable' THEN 'cobrar' ELSE 'pagar' END AS tipo,
                       l.partner_id, l.amount_residual AS monto,
                       l.move_id, NULL::integer AS loan_id
                  FROM account_move_line l
                  JOIN account_move m ON m.id = l.move_id
                  JOIN account_account a ON a.id = l.account_id
                  JOIN res_company c ON c.id = l.company_id
                 WHERE l.parent_state = 'posted'
                   AND a.account_type IN ('asset_receivable', 'liability_payable')
                   AND l.reconciled IS NOT TRUE
                   AND l.amount_residual <> 0
                UNION ALL
                -- Cuotas de deudas sin pagar: capital, intereses y seguros
                SELECT p.name, ll.date, p.company_id, c.currency_id, v.tipo,
                       p.acreedor_id, -v.monto, NULL::integer, p.id
                  FROM account_loan_line ll
                  JOIN account_loan p ON p.id = ll.loan_id
                  JOIN res_company c ON c.id = p.company_id
                  CROSS JOIN LATERAL (VALUES
                        ('deuda_capital', ll.principal),
                        ('deuda_interes', ll.interest),
                        ('deuda_otros', ll.otros)) AS v(tipo, monto)
                 WHERE ll.pagada IS NOT TRUE
                   AND p.active
                   AND p.state NOT IN ('cancelled', 'closed')
                   AND COALESCE(v.monto, 0) <> 0
                UNION ALL
                -- Movimientos previstos digitados a mano, con su repetición
                SELECT x.name, g.fecha::date, x.company_id, c.currency_id,
                       'manual_' || x.tipo,
                       x.partner_id,
                       CASE x.tipo WHEN 'ingreso' THEN x.monto ELSE -x.monto END,
                       NULL::integer, NULL::integer
                  FROM secadora_flujo_caja_manual x
                  JOIN res_company c ON c.id = x.company_id
                  CROSS JOIN LATERAL generate_series(
                        x.fecha::timestamp,
                        CASE WHEN x.repetir = 'no' THEN x.fecha::timestamp
                             ELSE COALESCE(x.hasta::timestamp, x.fecha + interval '12 months') END,
                        CASE x.repetir WHEN 'semanal' THEN interval '7 days'
                                       WHEN 'quincenal' THEN interval '15 days'
                                       ELSE interval '1 month' END) AS g(fecha)
                 WHERE x.active
            ) t
        """)
