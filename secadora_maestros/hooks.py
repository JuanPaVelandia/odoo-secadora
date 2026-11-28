# -*- coding: utf-8 -*-
"""Traslado de los maestros que ya existían en otros módulos.

Lugares y lotes nacieron en `bascula`; dueños y sociedades, en
`finca_labores`. Sus tablas y sus datos no cambian: lo único que cambia es qué
módulo figura como dueño de cada modelo, campo, vista y acción en
ir_model_data. Se reasigna aquí, antes de cargar este módulo, para que:

- este módulo actualice las vistas y acciones existentes en vez de crear otras;
- al actualizar bascula y finca_labores (que ya no los declaran) Odoo no
  intente borrar nada.

En una base nueva no hay nada que trasladar y el hook no hace nada.
"""
import logging

_logger = logging.getLogger(__name__)

DESTINO = 'secadora_maestros'

# Modelos completos: el modelo, todos sus campos, selecciones y restricciones.
MODELOS = {
    'bascula': ['secadora.lugar', 'secadora.lote'],
    'finca_labores': ['finca.socio'],
}

# Campos sueltos que otro módulo le agregaba a un modelo.
CAMPOS = {
    'finca_labores': [
        ('secadora.lugar', 'dueno_id'),
        ('res.partner', 'es_dueno_finca'),
        ('res.partner', 'finca_socio_ids'),
    ],
}

# Vistas, acciones y reglas, por su ID XML.
REGISTROS = {
    'bascula': [
        'view_secadora_lugar_list', 'view_secadora_lugar_form', 'view_secadora_lugar_search',
        'action_secadora_lugar', 'action_secadora_bodega',
        'view_secadora_lote_list', 'view_secadora_lote_form', 'view_secadora_lote_search',
        'action_secadora_lote',
        'lugar_company_rule',
    ],
    'finca_labores': [
        'view_partner_sociedad_finca_list', 'view_partner_sociedad_finca_form',
        'action_partner_sociedad_finca',
        'action_finca_fincas',
    ],
}

# Herencias que solo agregaban el dueño a las vistas de lugar: el campo ya
# está en la vista base. Se borran aquí porque finca_labores se actualiza
# después y, entre tanto, pondrían el campo dos veces.
VISTAS_SOBRANTES = {
    'finca_labores': ['view_secadora_lugar_form_finca', 'view_secadora_lugar_list_finca'],
}

_SIN_CHOQUE = """
    AND NOT EXISTS (
        SELECT 1 FROM ir_model_data x
         WHERE x.module = %(destino)s AND x.name = d.name)
"""


def _mover(cr, origen, modelo_registro, ids):
    if not ids:
        return 0
    cr.execute("""
        UPDATE ir_model_data d
           SET module = %(destino)s
         WHERE d.module = %(origen)s
           AND d.model = %(modelo)s
           AND d.res_id = ANY(%(ids)s)
    """ + _SIN_CHOQUE, {
        'destino': DESTINO, 'origen': origen, 'modelo': modelo_registro, 'ids': list(ids),
    })
    return cr.rowcount


def _ids(cr, consulta, parametros):
    cr.execute(consulta, parametros)
    return [fila[0] for fila in cr.fetchall()]


def _mover_campos(cr, origen, campos_ids):
    movidos = _mover(cr, origen, 'ir.model.fields', campos_ids)
    selecciones = _ids(
        cr, "SELECT id FROM ir_model_fields_selection WHERE field_id = ANY(%s)", (list(campos_ids),))
    return movidos + _mover(cr, origen, 'ir.model.fields.selection', selecciones)


def pre_init_hook(env):
    cr = env.cr
    cr.execute("SELECT id FROM ir_module_module WHERE name = %s", (DESTINO,))
    fila = cr.fetchone()
    modulo_destino_id = fila and fila[0]
    total = 0

    for origen, modelos in MODELOS.items():
        modelos_ids = _ids(cr, "SELECT id FROM ir_model WHERE model = ANY(%s)", (modelos,))
        if not modelos_ids:
            continue
        total += _mover(cr, origen, 'ir.model', modelos_ids)
        campos_ids = _ids(
            cr, "SELECT id FROM ir_model_fields WHERE model_id = ANY(%s)", (modelos_ids,))
        total += _mover_campos(cr, origen, campos_ids)
        restricciones = _ids(cr, """
            SELECT c.id FROM ir_model_constraint c
              JOIN ir_module_module m ON m.id = c.module
             WHERE c.model = ANY(%s) AND m.name = %s
        """, (modelos_ids, origen))
        total += _mover(cr, origen, 'ir.model.constraint', restricciones)
        if restricciones and modulo_destino_id:
            cr.execute("UPDATE ir_model_constraint SET module = %s WHERE id = ANY(%s)",
                       (modulo_destino_id, restricciones))

    for origen, campos in CAMPOS.items():
        for modelo, campo in campos:
            campos_ids = _ids(
                cr, "SELECT id FROM ir_model_fields WHERE model = %s AND name = %s", (modelo, campo))
            total += _mover_campos(cr, origen, campos_ids)

    for origen, nombres in REGISTROS.items():
        cr.execute("""
            UPDATE ir_model_data d
               SET module = %(destino)s
             WHERE d.module = %(origen)s AND d.name = ANY(%(nombres)s)
        """ + _SIN_CHOQUE, {'destino': DESTINO, 'origen': origen, 'nombres': nombres})
        total += cr.rowcount

    for origen, nombres in VISTAS_SOBRANTES.items():
        vistas = _ids(cr, """
            SELECT res_id FROM ir_model_data
             WHERE module = %s AND name = ANY(%s) AND model = 'ir.ui.view'
        """, (origen, nombres))
        if vistas:
            cr.execute("DELETE FROM ir_ui_view WHERE id = ANY(%s)", (vistas,))
            cr.execute("""
                DELETE FROM ir_model_data
                 WHERE module = %s AND name = ANY(%s) AND model = 'ir.ui.view'
            """, (origen, nombres))

    if total:
        _logger.info('secadora_maestros: %s identificadores trasladados desde bascula y '
                     'finca_labores (los datos no se tocan).', total)
