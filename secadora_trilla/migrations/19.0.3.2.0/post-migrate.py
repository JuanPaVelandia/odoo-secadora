# -*- coding: utf-8 -*-
"""El inventario de Odoo del producto trillado pasa de kg a bultos (granel
sigue en kg). Rehace los movimientos ya hechos de ventas y lotes liquidados."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['secadora.trilla.venta'].search([('stock_move_id', '!=', False)])._sincronizar_inventario()
    env['secadora.trilla.lote'].search([('state', 'in', ('liquidado', 'cerrado'))])._sincronizar_inventario()
