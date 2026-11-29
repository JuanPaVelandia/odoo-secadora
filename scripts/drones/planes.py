# -*- coding: utf-8 -*-
"""Planes de mantenimiento de los drones DJI T100 y sus generadores.

Tres planes por horas (contador «Horómetro»):

    1. Dron: servicio en SIATC cada 100 h de vuelo. La OT nace 25 h antes,
       porque el taller pide cita y tarda al menos 4 días.
    2. Generador: cambio de aceite cada 50 h (confirmado por el usuario el
       29-nov-2026; el plan 23 se creó en 100 h y se corrigió ese día).
    3. Generador: mantenimiento general (válvulas, bujía, filtro de aire)
       cada 300 h, con 25 h de anticipación.

El servicio de 100 h del dron está dicho en el grupo de WhatsApp «Drones» y
el aceite cada 50 h lo confirmó el usuario. Los 300 h del mantenimiento
general se dedujeron de las lecturas del grupo (alertas del equipo hacia
las 300 h) y quedaron aprobados el 28-nov-2026.

Cada línea se siembra con la hora del último servicio conocido y la hora
actual. Donde no hay registro de un mantenimiento general (JV 1 y JV 4) el
último queda en 0 y la línea queda vencida: ya tienen las alertas activas.
El script no genera ninguna OT. Es idempotente: no toca líneas ya sembradas.

Requiere maintenance_task_plan >= 19.0.1.4.0 (campo «anticipacion») y
correr antes seriales_y_lecturas.py.

    ssh odoo-vps "sudo -u odoo19 /opt/odoo19/odoo/odoo-venv/bin/python \\
        /opt/odoo19/odoo/odoo-bin shell -c /etc/odoo19.conf -d secadora_2 \\
        --no-http" < scripts/drones/planes.py

Por defecto SIMULA (termina en rollback). Para aplicar, APLICAR = True.
"""
APLICAR = False
ADMIN_UID = 2

DRONES = {40: 'DRON DJI T100 JV 1', 41: 'DRON DJI T100 JV 2',
          42: 'DRON DJI T100 JV 3', 39: 'DRON DJI T100 FT/JPV 1'}
GENERADORES = {302: 'GENERADOR DRON JV 1', 303: 'GENERADOR DRON JV 2',
               304: 'GENERADOR DRON JV 3', 305: 'GENERADOR DRON JV 4',
               306: 'GENERADOR DRON FT/JPV 1'}

# plan → equipo: (horas del último servicio, horas actuales)
PLANES = [
    {'name': 'Servicio en SIATC - Drones (100 h de vuelo)',
     'intervalo': 100.0, 'anticipacion': 25.0, 'equipos': DRONES,
     'descripcion': 'Servicio de las 100 horas de vuelo en SIATC (Yopal). Pedir cita: '
                    'el taller tarda al menos 4 días. Enviar el dron con 2 baterías y '
                    'el resumen de novedades del piloto.',
     # Tabla de Felipe del 21-nov y reporte del 27-nov (JV 3).
     'horas': {40: (296, 376), 41: (87, 133), 42: (176, 277), 39: (120, 214)}},
    {'name': 'Cambio de aceite - Generadores de drones (50 h)',
     'intervalo': 50.0, 'anticipacion': 0.0, 'equipos': GENERADORES,
     'descripcion': 'Cambio de aceite de motor (full sintético, el que indica cada '
                    'generador) y revisión del filtro de aire. Enviar foto de la '
                    'pantalla del control con las horas al hacer el cambio.',
     # JV 2 y FT/JPV 1: mantenimiento general en taller el 21-nov.
     'horas': {302: (373, 414), 303: (253, 253), 304: (299, 299),
               305: (262, 335), 306: (227, 227)}},
    {'name': 'Mantenimiento general - Generadores de drones (300 h)',
     'intervalo': 300.0, 'anticipacion': 25.0, 'equipos': GENERADORES,
     'descripcion': 'Ajuste de válvulas, mantenimiento de bujía y filtro de aire '
                    '(las tres alertas del equipo). Se hace en SIATC.',
     # JV 3 está en SIATC desde el 26-nov. JV 1 y JV 4 sin registro.
     'horas': {302: (0, 414), 303: (253, 253), 304: (299, 299),
               305: (0, 335), 306: (227, 227)}},
]

env = env(user=ADMIN_UID, context=dict(
    env.context, lang='es_CO',
    allowed_company_ids=env['res.company'].sudo().search([]).ids))
print(f'Base: {env.cr.dbname} | Modo: {"APLICAR" if APLICAR else "SIMULACRO"}')
Equipo = env['maintenance.equipment']
Plan = env['maintenance.task.plan']
OT = env['maintenance.request']
con_anticipacion = 'anticipacion' in Plan._fields
if not con_anticipacion:
    assert not APLICAR, 'Falta actualizar maintenance_task_plan (campo anticipacion).'
    print('AVISO: el módulo aún no tiene «anticipacion»; la simulación la ignora.')

contador = env['maintenance.counter.type'].search([('unit', '=ilike', 'horas')], limit=1)
assert contador, 'No hay tipo de contador en horas (Horómetro).'
compania = Plan.search([('name', '=', 'Cambio de aceite de motor (200 h)')],
                       limit=1).company_id or env.company
generadas = OT

for p in PLANES:
    equipos = Equipo.browse(list(p['equipos']))
    for eq in equipos:
        assert eq.exists() and eq.name == p['equipos'][eq.id], \
            f'{eq.id}: se esperaba {p["equipos"][eq.id]}, hay {eq.name}'
    vals = {'name': p['name'], 'description': p['descripcion'],
            'counter_type_id': contador.id, 'interval': p['intervalo'],
            'company_id': compania.id, 'equipment_ids': [(6, 0, equipos.ids)]}
    if con_anticipacion:
        vals['anticipacion'] = p['anticipacion']
    plan = Plan.search([('name', '=', p['name'])], limit=1)
    previas = set(plan.task_line_ids.ids)
    if plan:
        plan.write(vals)
    else:
        plan = Plan.create(vals)
    print(f'\n{p["name"]}  (cada {p["intervalo"]:.0f} h, OT {p["anticipacion"]:.0f} h antes)'
          f'{"  [ya existía]" if previas else ""}')
    for l in plan.task_line_ids.sorted(lambda l: l.equipment_id.name):
        if l.id in previas:
            print(f'   {l.equipment_id.name:26} ya sembrada')
            continue
        ultimo, actual = p['horas'][l.equipment_id.id]
        l.write({'last_counter_reading': ultimo, 'current_counter_reading': actual})
        # Este script NO genera OT (pedido del usuario, 28-nov-2026): solo
        # siembra el seguimiento.
        print(f'   {l.equipment_id.name:26} último {ultimo:>4} h  actual {actual:>4} h  '
              f'próximo {l.next_counter_reading:>4.0f} h  faltan {l.remaining:>5.0f} h'
              f'  [{l.state}]')

print(f'\nOT generadas: {len(generadas)}')
for r in generadas:
    print(f'   {r.ot_number}  {r.name}  ·  {r.equipment_id.name}  (cía {r.company_id.id})')
if APLICAR:
    env.cr.commit()
    print('*** COMMIT OK ***')
else:
    env.cr.rollback()
    print('*** SIMULACRO: rollback, no se escribió nada. ***')
