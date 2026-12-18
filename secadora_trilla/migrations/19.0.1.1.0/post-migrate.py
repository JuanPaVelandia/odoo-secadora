# -*- coding: utf-8 -*-
"""El costo estándar "Transporte seco" pasa a tomar los fletes reales del
seco (antes 10 $/kg fijo). Los datos del catálogo son noupdate, por eso se
cambia aquí. Solo toca la plantilla, no los lotes existentes."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    plantilla = env.ref('secadora_trilla.costo_plantilla_02', raise_if_not_found=False)
    if plantilla and plantilla.tarifa_origen == 'manual':
        plantilla.write({'tarifa_origen': 'fletes_entradas', 'tarifa_manual': 0.0})
