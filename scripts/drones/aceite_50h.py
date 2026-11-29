# -*- coding: utf-8 -*-
"""Corrige el plan de aceite de los generadores de drones: de 100 h a 50 h.

El plan se creó el 29-nov-2026 en 100 h y ese mismo día confirmaron que el
cambio es cada 50 h. Solo cambia intervalo y nombre; no genera OT (las que
queden vencidas las crea la tarea diaria de Odoo). Idempotente.
Por defecto SIMULA (rollback). Para aplicar, APLICAR = True.
"""
APLICAR = False
VIEJO = 'Cambio de aceite - Generadores de drones (100 h)'
NUEVO = 'Cambio de aceite - Generadores de drones (50 h)'

env = env(user=2, context=dict(env.context, lang='es_CO',
          allowed_company_ids=env['res.company'].sudo().search([]).ids))
print(f'Base: {env.cr.dbname} | Modo: {"APLICAR" if APLICAR else "SIMULACRO"}')
Plan = env['maintenance.task.plan']
plan = Plan.search([('name', 'in', (VIEJO, NUEVO))])
assert len(plan) == 1, f'se esperaba un plan, hay {len(plan)}'
antes = env['maintenance.request'].search_count([])
print(f'Plan {plan.id}: «{plan.name}» cada {plan.interval:.0f} h  →  «{NUEVO}» cada 50 h')
plan.write({'name': NUEVO, 'interval': 50.0})
for l in plan.task_line_ids.sorted(lambda l: l.equipment_id.name):
    print(f'   {l.equipment_id.name:26} último {l.last_counter_reading:>4.0f} h  '
          f'actual {l.current_counter_reading:>4.0f} h  próximo {l.next_counter_reading:>4.0f} h  '
          f'faltan {l.remaining:>4.0f} h  [{l.state}]')
print(f'OT creadas por este script: {env["maintenance.request"].search_count([]) - antes}')
if APLICAR:
    env.cr.commit()
    print('*** COMMIT OK ***')
else:
    env.cr.rollback()
    print('*** SIMULACRO: rollback, no se escribió nada. ***')
