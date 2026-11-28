# -*- coding: utf-8 -*-
{
    'name': 'Maestros',
    'version': '19.0.1.1.0',
    'category': 'Operations',
    'summary': 'Fincas, dueños, sociedades, bodegas, lotes y siembras por cosecha en un solo lugar',
    'description': """
        Maestros
        ========

        Catálogos núcleo de los que dependen báscula, calidad, labores y los
        demás módulos de la secadora:

        - Fincas y sus dueños; bodegas, plantas y otros lugares
        - Sociedades: fincas de varios dueños y la participación de cada socio
        - Lotes: la identidad permanente de cada lote de una finca
        - Siembras: las hectáreas de cada lote en cada cosecha, para que los
          rendimientos sean por lote y cosecha
        - Cosechas: las cuentas analíticas del plan Cosecha

        Es la base del grafo de módulos: no depende de ninguno de ellos.
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['base', 'mail', 'analytic'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/lugar_views.xml',
        'views/lote_siembra_views.xml',
        'views/lote_views.xml',
        'views/socio_views.xml',
        'wizard/preparar_cosecha_views.xml',
        'views/menu_views.xml',
    ],
    'pre_init_hook': 'pre_init_hook',
    'installable': True,
    'application': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
