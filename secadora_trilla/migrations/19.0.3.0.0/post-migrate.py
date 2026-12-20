# -*- coding: utf-8 -*-
"""El seco deja de registrarse por lote: se suma en la maquila con los pesajes
"Servicio de trilla". Marca Fedearroz como maquila y amarra los lotes y ventas
sin maquila a ella; borra la tabla de entradas, que ya no se usa."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Lugar = env['secadora.lugar']
    Lugar._trilla_marcar_fedearroz()
    fed = Lugar.search([('es_trilladora', '=', True)], limit=1)
    if fed:
        cr.execute("UPDATE secadora_trilla_lote SET lugar_trilla_id = %s WHERE lugar_trilla_id IS NULL", [fed.id])
        cr.execute("UPDATE secadora_trilla_venta SET origen_id = %s WHERE origen_id IS NULL", [fed.id])
    cr.execute("DROP TABLE IF EXISTS secadora_trilla_entrada CASCADE")
