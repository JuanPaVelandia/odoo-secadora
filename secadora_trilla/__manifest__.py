# -*- coding: utf-8 -*-
{
    'name': 'Trilla en maquila - Secadora La Gran Colombia',
    'version': '19.0.3.1.1',
    'category': 'Operations',
    'summary': 'Seco enviado a trillar, subproductos devueltos, ventas, costos y rendimientos',
    'description': """
        Trilla de arroz seco en maquilas (Fedearroz u otros molinos)
        ============================================================

        Reemplaza las hojas "6.x Trilla Fedearroz":
        - Seco en cada maquila: lo suman los pesajes de salida marcados "Envío a
          trilla" y lo consumen las trillas por PEPS (de ahí el flete del seco)
        - Subproductos que devuelve la trilladora (excelso, partido, cristal...)
        - Inventario único por dueño y maquila: las trillas lo llenan y las ventas salen de él
        - Reparto PEPS de cada venta a las trillas para valorarlas
        - Costos de la trilla (trilla, transporte, empaques, ICA, fomento...)
        - Fletes en Transporte para los viajes que paga el dueño
        - Facturas de venta en la empresa dueña e inventario en kg
        - Total neto, precio del seco, rendimientos (%RP, %GP, %IP) y saldos
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['bascula', 'secadora_maestros', 'mail', 'account', 'stock', 'secadora_transporte'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence_data.xml',
        'data/catalogo_data.xml',
        'data/tipo_operacion_data.xml',
        'views/catalogo_views.xml',
        'views/lote_views.xml',
        'views/venta_views.xml',
        'views/flete_views.xml',
        'views/maquila_views.xml',
        'wizard/facturar_wizard_views.xml',
        'views/menu_views.xml',
        'report/liquidacion_trilla_report.xml',
    ],
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
