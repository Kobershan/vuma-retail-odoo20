{
    'name': 'Vuma Import Middleware',
    'version': '1.4.0',
    'category': 'Data',
    'summary': 'Excel/CSV upload with header detection, reusable source-ERP mapping profiles '
               'and batch upsert into products, debtors and creditors.',
    'author': 'Cognify',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'product', 'stock', 'account', 'vuma_retail_ops'],
    'data': [
        'security/ir.access.csv',
        'data/arch_mappings.xml',
        'views/import_menus.xml',
        'views/import_templates.xml',
        'views/partner_import_views.xml',
    ],
    'installable': True,
}
