# -*- coding: utf-8 -*-
"""Crea un equipo de Mantenimiento que hace falta para asociarlo a una deuda.

Se corre dentro de `odoo shell`:

    EQUIPO_NOMBRE="CAMIONETA TOYOTA HILUX DJZ-189" EQUIPO_EMPRESA="JOSE EDUARDO VELANDIA OTALORA" \\
    EQUIPO_MODELO="Hilux 2021" EQUIPO_VEHICULO=1 [APLICAR=1] odoo-bin shell ... < crear_equipo.py

Si ya existe un equipo con ese nombre en la empresa, no hace nada.
"""
import os

nombre = os.environ['EQUIPO_NOMBRE'].strip()
empresa = env['res.company'].search([('name', '=ilike', os.environ['EQUIPO_EMPRESA'].strip())])
aplicar = os.environ.get('APLICAR') == '1'
if len(empresa) != 1:
    raise SystemExit('No se encontró la empresa %s' % os.environ['EQUIPO_EMPRESA'])
Equipo = env['maintenance.equipment'].with_company(empresa).with_context(lang='es_CO')
existente = Equipo.with_context(active_test=False).search([('name', '=', nombre), ('company_id', '=', empresa.id)])
if existente:
    print('Ya existe: %s (id %s). No se creó nada.' % (nombre, existente.ids))
else:
    vals = {'name': nombre, 'company_id': empresa.id}
    if os.environ.get('EQUIPO_MODELO'):
        vals['model'] = os.environ['EQUIPO_MODELO']
    if os.environ.get('EQUIPO_VEHICULO') == '1' and 'es_vehiculo' in Equipo._fields:
        vals['es_vehiculo'] = True
    equipo = Equipo.create(vals)
    equipo.with_context(lang='en_US').name = nombre
    env.flush_all()
    print('Equipo creado: %s (id %s) en %s' % (equipo.name, equipo.id, empresa.name))
if aplicar:
    env.cr.commit()
    print('GUARDADO.')
else:
    env.cr.rollback()
    print('SIMULACIÓN: no se guardó nada. Use APLICAR=1 para guardar.')
