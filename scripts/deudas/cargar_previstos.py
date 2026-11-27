# -*- coding: utf-8 -*-
"""Carga movimientos previstos en el flujo de caja (módulo secadora_flujo_caja).

Se corre dentro de `odoo shell`, igual que cargar_deudas.py:

    PREVISTOS_JSON=/ruta/previstos.json [APLICAR=1] odoo-bin shell ... < cargar_previstos.py

El JSON trae una "etiqueta": antes de crear, se borran los previstos cuya nota
empieza por esa etiqueta, así que repetir la carga reemplaza y no duplica.
Los previstos digitados a mano (con otra nota) no se tocan.
"""
import json
import os

datos = json.load(open(os.environ['PREVISTOS_JSON'], encoding='utf-8'))
aplicar = os.environ.get('APLICAR') == '1'
Previsto = env['secadora.flujo.caja.manual'].with_context(active_test=False)
empresas = {c.name.strip().upper(): c for c in env['res.company'].search([])}

viejos = Previsto.search([('nota', '=like', datos['etiqueta'] + '%')])
print('Previstos anteriores con esta etiqueta que se reemplazan: %d' % len(viejos))
viejos.unlink()

errores, vals = [], []
for p in datos['previstos']:
    empresa = empresas.get(p['empresa'].strip().upper())
    if not empresa:
        errores.append('No existe la empresa %s' % p['empresa'])
        continue
    vals.append({'company_id': empresa.id, 'fecha': p['fecha'], 'name': p['name'], 'tipo': p['tipo'],
                 'monto': p['monto'], 'nota': p['nota'], 'repetir': 'no'})
Previsto.create(vals)
env.flush_all()
print('Previstos creados: %d' % len(vals))
for empresa, mes, total in env['secadora.flujo.caja.linea']._read_group(
        [('tipo', '=', 'manual_egreso'), ('fecha', '>=', '2026-12-01'), ('fecha', '<', '2027-02-01')],
        ['company_id', 'fecha:month'], ['monto:sum']):
    print('  %-34s %s  %16s' % (empresa.name, mes.strftime('%Y-%m'), '{:,.0f}'.format(total)))
for e in errores:
    print('  ERROR: ' + e)
if aplicar and not errores:
    env.cr.commit()
    print('GUARDADO.')
else:
    env.cr.rollback()
    print('SIMULACIÓN: no se guardó nada. Use APLICAR=1 para guardar.')
