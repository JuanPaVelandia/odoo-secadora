# -*- coding: utf-8 -*-
{
    'name': 'Eventos DIAN de compras a crédito',
    'version': '19.0.1.0.0',
    'category': 'Accounting',
    'summary': 'Acuse, recibo del bien y aceptación automáticos para facturas de compra a crédito',
    'author': 'Secadora La Gran Colombia S.A.S',
    'depends': ['account', 'l10n_co_e_invoice'],
    'data': [
        'security/ir.model.access.csv',
        'data/plantilla_dian.xml',
        'data/cron.xml',
        'wizard/importar_excel_views.xml',
        'views/documento_views.xml',
        'views/account_move_views.xml',
        'views/res_company_views.xml',
        'views/menu.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}
