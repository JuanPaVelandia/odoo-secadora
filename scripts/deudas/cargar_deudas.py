# -*- coding: utf-8 -*-
"""Carga las deudas consolidadas en Contabilidad > Préstamos (módulo secadora_deudas).

Se corre dentro de `odoo shell`. Lee el JSON que arma construir_consolidado.py
(queda fuera del repo, junto a los documentos de los bancos).

    DEUDAS_JSON=/ruta/deudas.json odoo-bin shell -c ... -d BASE --no-http < cargar_deudas.py
    DEUDAS_JSON=/ruta/deudas.json APLICAR=1 odoo-bin shell ...     # guarda

Sin APLICAR=1 solo simula y deshace. Si hay errores no guarda, salvo con
FORZAR=1 (para bases de prueba donde falta algún equipo). Es repetible: la llave es empresa + número
de obligación; si la deuda ya existe y sigue en borrador, se reemplazan sus
datos y sus cuotas. Las deudas quedan en borrador: no generan asientos.
"""
import json
import os

ruta = os.environ['DEUDAS_JSON']
aplicar = os.environ.get('APLICAR') == '1'
forzar = os.environ.get('FORZAR') == '1'
datos = json.load(open(ruta, encoding='utf-8'))

Loan = env['account.loan'].with_context(tracking_disable=True)
Tipo = env['secadora.deuda.tipo']
errores, creadas, actualizadas, omitidas = [], 0, 0, 0

empresas = {c.name.strip().upper(): c for c in env['res.company'].search([])}


def buscar_empresa(nombre):
    n = nombre.strip().upper()
    if n in empresas:
        return empresas[n]
    hallada = [c for k, c in empresas.items() if n in k or k in n]
    return hallada[0] if len(hallada) == 1 else None


def buscar_acreedor(nit):
    # En esta base el NIT lleva el dígito de verificación pegado (890300279-4)
    P = env['res.partner'].with_context(active_test=False)
    p = P.search([('vat', '=like', nit + '%'), ('is_company', '=', True)], limit=1)
    return p or P.search([('vat', '=like', nit + '%')], limit=1)


def buscar_equipo(nombre, empresa):
    E = env['maintenance.equipment'].with_context(lang='es_CO')
    if nombre.startswith('#'):          # "#29": por id, para equipos con el nombre repetido
        return E.browse(int(nombre[1:])).exists()
    eq = E.search([('name', '=', nombre), ('company_id', '=', empresa.id)])
    return eq or E.search([('name', '=', nombre)])


for d in datos['deudas']:
    etiqueta = '%s %s' % (d['acreedor'], d['numero'])
    empresa = buscar_empresa(d['empresa'])
    acreedor = buscar_acreedor(d['acreedor_nit'])
    tipo = Tipo.with_context(active_test=False).search([('name', '=', d['tipo'])], limit=1)
    if not empresa or not acreedor or not tipo:
        errores.append('%s: falta %s' % (etiqueta, ', '.join(
            n for n, v in (('empresa ' + d['empresa'], empresa), ('acreedor ' + d['acreedor_nit'], acreedor),
                           ('tipo ' + d['tipo'], tipo)) if not v)))
        continue
    equipos = env['maintenance.equipment']
    for nombre in d['equipos']:
        eq = buscar_equipo(nombre, empresa)
        if len(eq) != 1:
            errores.append('%s: equipo "%s" %s' % (etiqueta, nombre, 'no existe' if not eq else 'está repetido'))
        else:
            equipos |= eq

    cuotas = [{
        'date': c['fecha'], 'principal': c['capital'], 'interest': c['interes'], 'otros': c['otros'],
        'pagada': c['pagada'], 'estimada': c['estimada'],
        'nota': ('POR CONFIRMAR si se pagó. ' if c.get('por_confirmar') else '') + (c['nota'] or ''),
    } for c in d['cuotas']]
    vals = {
        'name': d['nombre'], 'company_id': empresa.id, 'acreedor_id': acreedor.id, 'tipo_deuda_id': tipo.id,
        'numero_obligacion': d['numero'], 'date': d['fecha'] or False, 'amount_borrowed': d['monto'],
        'interest': round(sum(c['interes'] for c in d['cuotas']), 2), 'duration': len(cuotas),
        'tasa_tipo': d['tasa_tipo'] or False, 'tasa_interes': d['tasa'], 'tasa_referencia': d['tasa_referencia'] or False,
        'linea_credito': d['linea_credito'] or False, 'garantia': d['garantia'] or False,
        'opcion_compra': d['opcion_compra'], 'equipo_ids': [(6, 0, equipos.ids)],
        'saldo_banco': d['saldo_banco'], 'saldo_banco_fecha': d['saldo_banco_fecha'] or False,
        'plan_incompleto': d['plan_incompleto'],
        'notas': '\n'.join(x for x in (d['notas'], d['fuente'] and 'Fuente: ' + d['fuente']) if x) or False,
    }
    loan = Loan.with_context(active_test=False).search(
        [('company_id', '=', empresa.id), ('numero_obligacion', '=', d['numero'])])
    vals['active'] = True
    if len(loan) > 1:
        errores.append('%s: hay %d deudas con ese número' % (etiqueta, len(loan)))
        continue
    if loan and loan.state != 'draft':
        omitidas += 1
        print('  OMITIDA (ya no está en borrador): %s' % etiqueta)
        continue
    if loan:
        loan.line_ids.unlink()
        loan.write(vals)
        actualizadas += 1
    else:
        loan = Loan.with_company(empresa).create(vals)
        creadas += 1
    env['account.loan.line'].create([dict(c, loan_id=loan.id) for c in cuotas])

# Deudas que ya no van en esa empresa (por ejemplo, las que se repartieron
# entre otras): se archivan, no se borran.
archivadas = 0
for a in datos.get('archivar', []):
    empresa = buscar_empresa(a['empresa'])
    vieja = empresa and Loan.search([('company_id', '=', empresa.id), ('numero_obligacion', '=', a['numero'])])
    if vieja and all(v.state == 'draft' for v in vieja):
        vieja.write({'active': False})
        archivadas += len(vieja)
        print('  ARCHIVADA: %s %s' % (a['empresa'], a['numero']))

env.flush_all()
print('\nDeudas archivadas: %d' % archivadas)
print('\nDeudas creadas: %d, actualizadas: %d, omitidas: %d' % (creadas, actualizadas, omitidas))
for grupo in Loan._read_group([('numero_obligacion', '!=', False)], ['company_id'],
                              ['__count', 'saldo_capital:sum', 'saldo_banco:sum']):
    print('  %-34s %2d deudas   saldo de capital %18s' % (grupo[0].name, grupo[1], '{:,.0f}'.format(grupo[2])))
if errores:
    print('\nERRORES (%d):' % len(errores))
    for e in errores:
        print('  - ' + e)
if aplicar and (forzar or not errores):
    env.cr.commit()
    print('\nGUARDADO.')
else:
    env.cr.rollback()
    print('\nSIMULACIÓN: no se guardó nada.' + (' Corrija los errores antes de aplicar.' if errores else ' Use APLICAR=1 para guardar.'))
