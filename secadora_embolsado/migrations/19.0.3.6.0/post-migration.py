# -*- coding: utf-8 -*-
"""Ubica las silobolsas de José Velandia según el layout del patio.

Fuente: "LAYOUT JOSE EDUARDO VELANDIA .XLSX" (dic-2026). El número de cada
silobolsa del layout es el de SB-00NN. La 52 y la 53 no aparecen en el layout:
quedan sin ubicar para asignarlas a mano. Solo se llenan las que están vacías
de ubicación, así que correr esto otra vez no pisa lo que se haya corregido.
"""

BLOQUES = {
    'p1a': list(range(1, 16)),
    'p1b': list(range(16, 26)),
    'p2a': list(range(26, 42)),
    'p2b': list(range(42, 52)) + list(range(54, 60)),
}
TITULOS = set(range(1, 25)) | {26, 27, 42}


def migrate(cr, version):
    for bloque, numeros in BLOQUES.items():
        for numero in numeros:
            cr.execute("""
                UPDATE secadora_silobolsa
                   SET bloque_layout = %s,
                       orden_layout = %s,
                       custodia = %s
                 WHERE name = %s
                   AND bloque_layout IS NULL
            """, (bloque, numero, 'titulos' if numero in TITULOS else 'excedente',
                  'SB-%04d' % numero))
    cr.execute("""
        UPDATE secadora_silobolsa
           SET sentido_desembolsado = 'desde_final'
         WHERE sentido_desembolsado IS NULL
    """)
