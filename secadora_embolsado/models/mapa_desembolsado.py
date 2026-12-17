# -*- coding: utf-8 -*-
"""Datos del mapa de desembolsado.

Junta en un solo JSON lo que pinta la pantalla "Mapa de desembolsado":
silobolsas por bloque del patio, cuánto les queda y, por cada camión que
salió de ellas, si el laboratorio de la mula coincide con el del embolsado.

Cómo se ubica cada camión dentro de la silobolsa: los kilos que salieron se
acumulan en orden de fecha; la mitad de los kilos de un camión, sobre lo
embolsado, dice qué fracción de la bolsa iba saliendo. Si se desembolsa desde
el final, esa fracción se cuenta desde el final. La bolsa se divide en tercios
(inicio, mitad, final) y el camión se compara con la muestra de ese tercio.
Las fechas de los análisis del embolsado no sirven para ubicarlos (se
digitaron días después), por eso los tercios son fijos.
"""

from odoo import models, api

PARAMETROS = [
    # (campo del análisis, etiqueta, parámetro de tolerancia, tolerancia por defecto)
    ('humedad', 'Humedad', 'secadora_embolsado.tolerancia_humedad', 0.5),
    ('impurezas', 'Impurezas', 'secadora_embolsado.tolerancia_impurezas', 2.0),
    ('grano_partido', 'Grano partido', 'secadora_embolsado.tolerancia_grano_partido', 4.0),
]
ETAPAS = ['inicio', 'mitad', 'final']
BLOQUES = [
    # Orden en que se dibujan (como en el layout: arriba izquierda → abajo derecha)
    ('p2b', 'Patio 2 · Bloque B'),
    ('p1b', 'Patio 1 · Bloque B'),
    ('p2a', 'Patio 2 · Bloque A'),
    ('p1a', 'Patio 1 · Bloque A'),
]
SEMAFORO_ORDEN = {'verde': 0, 'ambar': 1, 'rojo': 2}


def _etapa_de_seccion(texto):
    """INICIO / MITAD / FINAL a partir del texto libre de la sección."""
    t = (texto or '').upper()
    if 'INIC' in t or 'INCIO' in t:
        return 'inicio'
    if 'MITAD' in t:
        return 'mitad'
    if 'FINAL' in t:
        return 'final'
    return None


def _valor_valido(valor):
    """Cero significa "no medido"; más de 100 % es un error de digitación."""
    return valor is not None and 0 < valor <= 100


def _etapa_de_posicion(pos):
    if pos < 1 / 3:
        return 'inicio'
    if pos < 2 / 3:
        return 'mitad'
    return 'final'


class SilobolsaMapa(models.Model):
    _inherit = 'secadora.silobolsa'

    @api.model
    def _tolerancias_mapa(self):
        icp = self.env['ir.config_parameter'].sudo()
        tol = {}
        for campo, _label, clave, defecto in PARAMETROS:
            try:
                tol[campo] = float(icp.get_param(clave, defecto))
            except (TypeError, ValueError):
                tol[campo] = defecto
        return tol

    def _perfil_embolsado(self):
        """Promedio por etapa (los 3 puntos de la línea juntos) de cada parámetro."""
        self.ensure_one()
        acum = {e: {c: [] for c, *_ in PARAMETROS + [('temperatura',)]} for e in ETAPAS}
        for lab in self.analisis_lab_ids.filtered(lambda a: a.state == 'confirmado'):
            etapa = _etapa_de_seccion(lab.seccion_silobolsa)
            if not etapa:
                continue
            for campo in acum[etapa]:
                valor = lab[campo]
                if _valor_valido(valor):
                    acum[etapa][campo].append(valor)
        perfil = {}
        for etapa, campos in acum.items():
            perfil[etapa] = {
                c: (round(sum(v) / len(v), 2) if v else None) for c, v in campos.items()
            }
            perfil[etapa]['n'] = max((len(v) for v in campos.values()), default=0)
        return perfil

    @staticmethod
    def _esperado(perfil, etapa, campo):
        """Valor del embolsado en esa etapa; si falta, el de la etapa más cercana."""
        orden = {
            'inicio': ['inicio', 'mitad', 'final'],
            'mitad': ['mitad', 'inicio', 'final'],
            'final': ['final', 'mitad', 'inicio'],
        }[etapa]
        for e in orden:
            valor = perfil.get(e, {}).get(campo)
            if valor is not None:
                return valor
        return None

    @staticmethod
    def _semaforo(diferencia, tolerancia):
        d = abs(diferencia)
        if d <= tolerancia:
            return 'verde'
        if d <= 2 * tolerancia:
            return 'ambar'
        return 'rojo'

    @api.model
    def get_mapa_desembolsado(self):
        tol = self._tolerancias_mapa()
        silobolsas = self.search([
            ('peso_total_kg', '>', 0),
            '|', ('bloque_layout', '!=', False), ('state', '!=', 'vaciado'),
        ])

        perfiles = {s.id: s._perfil_embolsado() for s in silobolsas}

        # --- Posición de cada línea de salida dentro de su silobolsa ---
        Linea = self.env['secadora.pesaje.origen.arroz']
        lineas = Linea.search([
            ('pesaje_state', '=', 'completado'),
            ('tipo_origen', '=', 'silobolsa'),
            ('silobolsa_id', 'in', silobolsas.ids),
        ])
        lineas = lineas.sorted(key=lambda l: (l.fecha or l.create_date, l.pesaje_id.id, l.id))
        acumulado = {}
        pos_linea = {}
        for linea in lineas:
            sb = linea.silobolsa_id
            antes = acumulado.get(sb.id, 0.0)
            medio = antes + linea.peso_kg / 2.0
            acumulado[sb.id] = antes + linea.peso_kg
            frac = min(medio / sb.peso_total_kg, 1.0) if sb.peso_total_kg else 1.0
            pos = 1.0 - frac if sb.sentido_desembolsado == 'desde_final' else frac
            etapa = _etapa_de_posicion(pos)
            pos_linea[linea.id] = {
                'posicion': round(pos, 4),
                'etapa': etapa,
                'esperado': {c: self._esperado(perfiles[sb.id], etapa, c)
                             for c, *_ in PARAMETROS},
            }

        # --- Camiones: mula vs lo esperado ---
        pesajes = lineas.mapped('pesaje_id')
        labs = self.env['secadora.analisis.lab'].search([
            ('pesaje_id', 'in', pesajes.ids),
            ('state', '!=', 'cancelado'),
        ]) if pesajes else self.env['secadora.analisis.lab']
        labs_por_pesaje = {}
        for lab in labs:
            labs_por_pesaje.setdefault(lab.pesaje_id.id, []).append(lab)

        camiones = {}
        for pesaje in pesajes:
            todas = pesaje.origen_arroz_ids
            de_silobolsa = todas.filtered(
                lambda l: l.tipo_origen == 'silobolsa' and l.id in pos_linea)
            con_silo = bool(todas - de_silobolsa)
            mezcla = len(de_silobolsa) > 1
            kg_total = sum(de_silobolsa.mapped('peso_kg'))

            esperado = {}
            for campo, *_ in PARAMETROS:
                valores = [(pos_linea[l.id]['esperado'][campo], l.peso_kg) for l in de_silobolsa]
                if kg_total and all(v is not None for v, _k in valores):
                    esperado[campo] = round(sum(v * k for v, k in valores) / kg_total, 2)
                else:
                    esperado[campo] = None

            muestras = []
            for lab in sorted(labs_por_pesaje.get(pesaje.id, []),
                              key=lambda a: (a.fecha_hora or a.create_date, a.id)):
                comparacion = {}
                peor = None
                for campo, *_ in PARAMETROS:
                    valor = lab[campo]
                    if not _valor_valido(valor):
                        comparacion[campo] = {'mula': None, 'esperado': esperado[campo]}
                        continue
                    item = {'mula': round(valor, 2), 'esperado': esperado[campo]}
                    if esperado[campo] is not None and not con_silo:
                        dif = round(valor - esperado[campo], 2)
                        item['diferencia'] = dif
                        item['semaforo'] = self._semaforo(dif, tol[campo])
                        if peor is None or SEMAFORO_ORDEN[item['semaforo']] > SEMAFORO_ORDEN[peor]:
                            peor = item['semaforo']
                    comparacion[campo] = item
                muestras.append({
                    'id': lab.id,
                    'name': lab.name,
                    'estado': lab.state,
                    'parametros': comparacion,
                    'semaforo': peor,
                })

            semaforo = None
            for m in muestras:
                if m['semaforo'] and (semaforo is None or
                                      SEMAFORO_ORDEN[m['semaforo']] > SEMAFORO_ORDEN[semaforo]):
                    semaforo = m['semaforo']

            camiones[pesaje.id] = {
                'pesaje_id': pesaje.id,
                'pesaje': pesaje.name,
                'fecha': pesaje.hora_salida and pesaje.hora_salida.isoformat(sep=' ', timespec='minutes') or '',
                'placa': pesaje.placa_texto or '',
                'neto_kg': round(pesaje.peso_neto or 0.0),
                'origenes': ', '.join(n for n in todas.mapped('origen_nombre') if n),
                'mezcla': mezcla,
                'con_silo': con_silo,
                'comparable': not con_silo and bool(muestras),
                'muestras': muestras,
                'semaforo': semaforo,
            }

        # --- Silobolsas ---
        def datos_silobolsa(sb):
            emb = sb.peso_total_kg
            vacia = sb.state == 'vaciado'
            restante = 0.0 if vacia else max(sb.saldo_kg, 0.0)
            salidas = []
            for linea in lineas.filtered(lambda l: l.silobolsa_id == sb):
                camion = camiones[linea.pesaje_id.id]
                salidas.append(dict(
                    camion,
                    linea_id=linea.id,
                    kg=round(linea.peso_kg),
                    posicion=pos_linea[linea.id]['posicion'],
                    etapa=pos_linea[linea.id]['etapa'],
                    esperado_silobolsa=pos_linea[linea.id]['esperado'],
                ))
            return {
                'id': sb.id,
                'name': sb.name,
                'numero': sb.orden_layout,
                'bloque': sb.bloque_layout or False,
                'custodia': sb.custodia or False,
                'sentido': sb.sentido_desembolsado,
                'estado': sb.state,
                'notas': sb.notas or '',
                'embolsado_kg': round(emb),
                'desembolsado_kg': round(sb.desembolsado_kg),
                'saldo_kg': round(sb.saldo_kg),
                'restante_frac': round(restante / emb, 4) if emb else 0.0,
                'avance_pct': round(sb.desembolsado_kg / emb * 100.0, 1) if emb else 0.0,
                'diferencia_kg': round(sb.diferencia_kg),
                'en_desembolsado': bool(sb.desembolsado_kg) and not vacia,
                'perfil': perfiles[sb.id],
                'salidas': salidas,
                'siguiente': False,
            }

        bloques = []
        sin_ubicar = []
        for codigo, nombre in BLOQUES:
            del_bloque = silobolsas.filtered(lambda s: s.bloque_layout == codigo).sorted(
                key=lambda s: (s.orden_layout, s.name))
            items = [datos_silobolsa(s) for s in del_bloque]
            # La siguiente en turno: si el bloque ya empezó a desembolsarse, la de
            # más a la derecha que aún no se toca (o la de más a la izquierda si
            # se va desde el inicio).
            empezado = any(i['desembolsado_kg'] for i in items)
            if empezado and not any(i['en_desembolsado'] for i in items):
                pendientes = [i for i in items if not i['desembolsado_kg'] and i['estado'] != 'vaciado']
                if pendientes:
                    pendientes[-1]['siguiente'] = True
            bloques.append({'codigo': codigo, 'nombre': nombre, 'silobolsas': items})
        for sb in silobolsas.filtered(lambda s: not s.bloque_layout).sorted('name'):
            sin_ubicar.append(datos_silobolsa(sb))

        ubicadas = [i for b in bloques for i in b['silobolsas']]
        todas = ubicadas + sin_ubicar
        muestras_eval = [m for c in camiones.values() if c['comparable']
                         for m in c['muestras'] if m['semaforo']]
        return {
            'parametros': [{'campo': c, 'label': l, 'tolerancia': tol[c]} for c, l, *_ in PARAMETROS],
            'bloques': bloques,
            'sin_ubicar': sin_ubicar,
            'max_embolsado_kg': max([i['embolsado_kg'] for i in todas] or [1]),
            'totales': {
                'embolsado_kg': sum(i['embolsado_kg'] for i in ubicadas),
                'desembolsado_kg': sum(i['desembolsado_kg'] for i in ubicadas),
                'saldo_kg': sum(max(i['saldo_kg'], 0) for i in ubicadas if i['estado'] != 'vaciado'),
                'silobolsas': len(ubicadas),
                'vacias': len([i for i in ubicadas if i['estado'] == 'vaciado']),
                'en_curso': len([i for i in ubicadas if i['en_desembolsado']]),
                'camiones': len(camiones),
                'muestras': len(muestras_eval),
                'coinciden': len([m for m in muestras_eval if m['semaforo'] == 'verde']),
            },
        }
