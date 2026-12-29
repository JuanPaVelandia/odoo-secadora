# -*- coding: utf-8 -*-
{
    'name': 'Embolsado en Silobolsas',
    'version': '19.0.3.7.0',
    'category': 'Operations',
    'summary': 'Registro de llenado de silobolsas con arroz en proceso',
    'description': """
        Embolsado en Silobolsas - Secadora La Gran Colombia
        ===================================================

        Funcionalidades:
        - Historial de taras (peso vacío) por pareja tractor+tolvo
        - Registro ágil de viajes con peso lleno capturado de la báscula en vivo
        - Panel de silobolsas: peso acumulado, fechas de embolsado inicial y final
        - Descuento del arroz embolsado del contenedor del tablero
        - Consumo del insumo silobolsa del inventario al llenar cada bolsa
        - Análisis de laboratorio por secciones del silobolsa
        - Estimación de peso seco (doble descuento) en contenedores configurados
        - Desembolsado desde el pesaje de salida (varias silobolsas y silos), con saldo y diferencia por silobolsa
        - Mapa de desembolsado sobre el layout del patio, con el laboratorio de la mula contra el del embolsado
        - Certificado diario de inventarios en PDF, firmado y enviado por correo
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['bascula', 'secadora_bascula', 'secadora_tablero', 'secadora_calidad', 'stock', 'mail', 'maintenance'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence_data.xml',
        'data/config_parameter_data.xml',
        'data/cron_data.xml',
        'views/silobolsa_views.xml',
        'views/embolsado_viaje_views.xml',
        'views/embolsado_combo_views.xml',
        'views/embolsado_tara_views.xml',
        'views/sitio_muestra_views.xml',
        'views/posicion_arroz_views.xml',
        'views/orden_servicio_views.xml',
        'views/analisis_lab_views.xml',
        'views/certificado_inventario_views.xml',
        'views/desembolsado_views.xml',
        'report/certificado_inventario_report.xml',
        'wizard/registrar_viaje_wizard_views.xml',
        'views/menu_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'secadora_embolsado/static/src/js/peso_embolsado_field.js',
            'secadora_embolsado/static/src/js/tablero_grid_embolsado.js',
            'secadora_embolsado/static/src/xml/tablero_grid_embolsado.xml',
            'secadora_embolsado/static/src/css/mapa_desembolsado.css',
            'secadora_embolsado/static/src/js/mapa_desembolsado.js',
            'secadora_embolsado/static/src/xml/mapa_desembolsado.xml',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
    'post_init_hook': '_crear_producto_silobolsa',
}
