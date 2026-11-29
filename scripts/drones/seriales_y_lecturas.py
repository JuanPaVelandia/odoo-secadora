# -*- coding: utf-8 -*-
"""Identidad y horas iniciales de los drones y sus generadores.

Los generadores DJI se nombran en el grupo de WhatsApp por el dron que
acompañan y rotan entre fincas (hubo dos «JV3» a la vez). Lo único fijo es
el serial de la placa controladora, que sale en la pantalla «Detalles de
Dispositivo de carga» del control. Este script:

    1. pone ese serial en cada GENERADOR DRON (campo «Número de serie»),
    2. registra las horas leídas de las fotos del grupo (oct–nov 2026)
       como lecturas de horómetro de generadores y drones.

No crea planes: eso va aparte, cuando estén definidos los intervalos. Las
lecturas entran como histórico (no disparan OT). Es idempotente.

    ssh odoo-vps "sudo -u odoo19 /opt/odoo19/odoo/odoo-venv/bin/python \\
        /opt/odoo19/odoo/odoo-bin shell -c /etc/odoo19.conf -d secadora_2 \\
        --no-http" < scripts/drones/seriales_y_lecturas.py

Por defecto SIMULA (termina en rollback). Para aplicar, APLICAR = True.
"""
APLICAR = False
ADMIN_UID = 2

# id → (nombre esperado, serial de la placa, [(fecha, horas, nota)])
GENERADORES = {
    302: ('GENERADOR DRON JV 1', '8WFZP7AK310040',
          [('2026-11-27', 414, 'Foto del control, grupo Drones')]),
    303: ('GENERADOR DRON JV 2', '8WFZQ25K320174',
          [('2026-11-22', 253, 'Foto del control, grupo Drones')]),
    # En el grupo le decían «JV3» al del Cairo y al de Palmarito: el del
    # Cairo es el JV 3 y el de Palmarito el JV 4 (confirmado 28-nov-2026).
    304: ('GENERADOR DRON JV 3', '8WFZP6JK312027',
          [('2026-11-12', 246, 'Foto del control al cambio de aceite'),
           ('2026-11-26', 299, 'Foto del control al cambio de aceite')]),
    305: ('GENERADOR DRON JV 4', '8WFZQ1NK320023',
          [('2026-10-16', 262, 'Foto del control al cambio de aceite'),
           ('2026-11-27', 335, 'Foto del control, grupo Drones')]),
    306: ('GENERADOR DRON FT/JPV 1', '8WFZPBBK310178',
          [('2026-11-22', 227, 'Foto del control, grupo Drones')]),
}

# Horas de vuelo: tabla resumen de Felipe del 21-nov y reporte del 27-nov.
DRONES = {
    40: ('DRON DJI T100 JV 1', [('2026-11-21', 376, 'Resumen de mantenimientos, grupo Drones')]),
    41: ('DRON DJI T100 JV 2', [('2026-11-21', 133, 'Resumen de mantenimientos, grupo Drones')]),
    42: ('DRON DJI T100 JV 3', [('2026-11-21', 248, 'Resumen de mantenimientos, grupo Drones'),
                                ('2026-11-27', 277, 'Foto del control, grupo Drones')]),
    39: ('DRON DJI T100 FT/JPV 1', [('2026-11-21', 214, 'Resumen de mantenimientos, grupo Drones')]),
}

env = env(user=ADMIN_UID, context=dict(
    env.context, lang='es_CO', importando_historico=True, skip_task_plan_update=True,
    allowed_company_ids=env['res.company'].sudo().search([]).ids))
print(f'Base: {env.cr.dbname} | Modo: {"APLICAR" if APLICAR else "SIMULACRO"}')
Equipo = env['maintenance.equipment']
Lectura = env['maintenance.horometro.reading']


def lecturas(eq, filas):
    for fecha, horas, nota in filas:
        if Lectura.search_count([('equipment_id', '=', eq.id), ('date', '=', fecha),
                                 ('value', '=', horas)]):
            print(f'      = ya está {fecha}: {horas} h')
            continue
        Lectura.create({'equipment_id': eq.id, 'date': fecha, 'value': horas, 'notes': nota})
        print(f'      + lectura {fecha}: {horas} h')


for eid, (nombre, serial, filas) in GENERADORES.items():
    eq = Equipo.browse(eid)
    assert eq.exists() and eq.name == nombre, f'{eid}: se esperaba {nombre}, hay {eq.name}'
    otro = Equipo.search([('serial_no', '=', serial), ('id', '!=', eid)])
    assert not otro, f'serial {serial} ya está en {otro.mapped("name")}'
    print(f'\n{nombre} (id {eid})  serial: {eq.serial_no or "—"} → {serial}')
    if eq.serial_no != serial:
        eq.serial_no = serial
    lecturas(eq, filas)

for eid, (nombre, filas) in DRONES.items():
    eq = Equipo.browse(eid)
    assert eq.exists() and eq.name == nombre, f'{eid}: se esperaba {nombre}, hay {eq.name}'
    print(f'\n{nombre} (id {eid})')
    lecturas(eq, filas)

ots = env['maintenance.request'].search_count([('create_date', '>=', env.cr.now())])
print(f'\nOT creadas por este script: {ots}')
if APLICAR:
    env.cr.commit()
    print('*** COMMIT OK ***')
else:
    env.cr.rollback()
    print('*** SIMULACRO: rollback, no se escribió nada. ***')
