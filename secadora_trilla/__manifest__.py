# -*- coding: utf-8 -*-
{
    'name': 'Trilla en Fedearroz - Secadora La Gran Colombia',
    'version': '19.0.2.0.0',
    'category': 'Operations',
    'summary': 'Seco enviado a trillar, subproductos devueltos, ventas, costos y rendimientos',
    'description': """
        Trilla de arroz seco en Fedearroz
        =================================

        Reemplaza las hojas "6.x Trilla Fedearroz":
        - Viajes de seco enviados a trillar (ligables a pesajes de salida)
        - Subproductos que devuelve la trilladora (excelso, partido, cristal...)
        - Inventario único por dueño: las trillas lo llenan y las ventas salen de él
        - Reparto PEPS de cada venta a las trillas para valorarlas
        - Costos de la trilla (trilla, transporte, empaques, ICA, fomento...)
        - Fletes en Transporte para los viajes que paga el dueño
        - Facturas de venta en la empresa dueña e inventario en kg
        - Total neto, precio del seco, rendimientos (%RP, %GP, %IP) y saldos
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['bascula', 'mail', 'account', 'stock', 'secadora_transporte'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence_data.xml',
        'data/catalogo_data.xml',
        'views/catalogo_views.xml',
        'views/lote_views.xml',
        'views/venta_views.xml',
        'views/flete_views.xml',
        'wizard/facturar_wizard_views.xml',
        'views/menu_views.xml',
        'report/liquidacion_trilla_report.xml',
    ],
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
