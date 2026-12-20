# -*- coding: utf-8 -*-

from odoo import models, fields, tools


class TrillaSaldo(models.Model):
    """Inventario único de producto trillado por dueño y producto:
    lo que entró de las trillas liquidadas menos lo vendido."""
    _name = 'secadora.trilla.saldo'
    _description = 'Saldo de producto trillado'
    _auto = False
    _order = 'company_id, sequence'

    company_id = fields.Many2one('res.company', string='Dueño', readonly=True)
    producto_id = fields.Many2one('secadora.trilla.producto', string='Producto', readonly=True)
    sequence = fields.Integer(readonly=True)
    kg_producido = fields.Float(string='Producido (kg)', digits=(12, 0), readonly=True)
    kg_vendido = fields.Float(string='Vendido (kg)', digits=(12, 0), readonly=True)
    kg_saldo = fields.Float(string='Saldo (kg)', digits=(12, 0), readonly=True)
    bultos_saldo = fields.Float(string='Saldo (bultos)', digits=(12, 0), readonly=True)
    kg_pendiente = fields.Float(
        string='Vendido sin trilla (kg)', digits=(12, 0), readonly=True,
        help='Ventas que todavía no cubre ninguna trilla liquidada (se despachó antes de liquidar).')

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE VIEW {self._table} AS (
                WITH mov AS (
                    SELECT l.company_id, s.producto_venta_id AS producto_id,
                           r.kg AS producido, 0.0 AS vendido, 0.0 AS pendiente
                      FROM secadora_trilla_resultado r
                      JOIN secadora_trilla_lote l ON l.id = r.lote_id
                      JOIN secadora_trilla_subproducto s ON s.id = r.subproducto_id
                     WHERE l.state IN ('liquidado', 'cerrado')
                    UNION ALL
                    SELECT v.company_id, v.producto_id, 0.0, v.kg, 0.0
                      FROM secadora_trilla_venta v
                    UNION ALL
                    SELECT a.company_id, a.producto_id, 0.0, 0.0, a.kg
                      FROM secadora_trilla_asignacion a
                     WHERE a.lote_id IS NULL
                )
                SELECT row_number() OVER () AS id,
                       mov.company_id, mov.producto_id, p.sequence,
                       SUM(producido) AS kg_producido,
                       SUM(vendido) AS kg_vendido,
                       SUM(producido) - SUM(vendido) AS kg_saldo,
                       CASE WHEN COALESCE(p.peso_empaque, 0) > 0
                            THEN (SUM(producido) - SUM(vendido)) / p.peso_empaque END AS bultos_saldo,
                       SUM(pendiente) AS kg_pendiente
                  FROM mov
                  JOIN secadora_trilla_producto p ON p.id = mov.producto_id
                 GROUP BY mov.company_id, mov.producto_id, p.sequence, p.peso_empaque
            )
        """)
