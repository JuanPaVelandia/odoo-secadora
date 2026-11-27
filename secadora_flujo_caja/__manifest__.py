# -*- coding: utf-8 -*-
{
    'name': 'Flujo de caja proyectado',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Proyección de caja por semana o mes: bancos, por cobrar, por pagar y cuotas de deudas',
    'description': """
        Flujo de caja proyectado
        ========================

        Junta en una sola proyección, por semana o por mes y por empresa:

        - el saldo inicial de bancos y caja (el de la contabilidad, o uno
          digitado a mano mientras los extractos no estén al día);
        - las facturas por cobrar y por pagar, según su vencimiento;
        - las cuotas de las deudas que faltan por pagar (capital, intereses
          y seguros), del módulo Deudas;
        - movimientos previstos digitados a mano (nómina, arriendos, ventas
          esperadas), con repetición semanal, quincenal o mensual.

        No genera asientos: solo lee.
    """,
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['account', 'secadora_deudas'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/flujo_caja_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
