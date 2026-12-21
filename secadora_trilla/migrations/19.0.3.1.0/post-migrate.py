# -*- coding: utf-8 -*-
"""'Envío a trilla' pasa a ser casilla propia del pesaje: se marca en las
salidas a una maquila con arroz de una de nuestras empresas, sin importar
el tipo de operación (p. ej. la salida de un secamiento que va a trillar)."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    pesajes = env['secadora.pesaje'].search([
        ('direccion', '=', 'salida'), ('destino_id.es_trilladora', '=', True)])
    env.add_to_compute(pesajes._fields['es_envio_trilla'], pesajes)
    pesajes.flush_recordset(['es_envio_trilla'])
    claves = pesajes.filtered('es_envio_trilla')._trilla_claves()
    if claves:
        env['secadora.trilla.consumo']._recalcular(claves)
