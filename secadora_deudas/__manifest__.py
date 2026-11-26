# -*- coding: utf-8 -*-
{
    'name': 'Deudas',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Tipo de deuda, acreedor y equipos en leasing sobre los préstamos de Odoo',
    'description': """
        Deudas
        ======

        Completa los préstamos de Contabilidad (account_loans) con los datos
        que hacen falta para llevar todas las deudas en un solo sitio:

        - Tipo de deuda (leasing, libre inversión, crédito de cosecha...),
          configurable.
        - Acreedor, número de obligación, tasa y garantía.
        - Si la deuda es un leasing, los equipos de Mantenimiento que
          financia; desde el equipo se ve su leasing.
        - Cuotas con seguros, marca de pagada y saldo de capital sin
          depender de los asientos; listado de cuotas por pagar por mes,
          empresa y acreedor.
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['account_loans', 'maintenance'],
    'data': [
        'security/ir.model.access.csv',
        'data/deuda_tipo_data.xml',
        'views/deuda_tipo_views.xml',
        'views/account_loan_views.xml',
        'views/maintenance_equipment_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
