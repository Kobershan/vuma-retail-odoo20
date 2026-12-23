# -*- coding: utf-8 -*-
{
    'name': 'Vuma Commercial & Customer Growth',
    'version': '1.0.0',
    'category': 'Sales/Retail',
    'summary': 'Customer rebate agreements with claims and credit notes, '
               'marketing campaigns with lead/order attribution, customer '
               'segments, loyalty/gift cards and B2B portal reorder and '
               'credit visibility.',
    'description': """
Vuma Commercial & Customer Growth
=================================

* Customer volume/contract rebate agreements; claims computed from posted
  invoices and converted to credit notes;
* Marketing campaigns with budget, actual revenue and attribution from leads
  and sales orders;
* Customer segmentation and marketing consent on partners;
* Installs Odoo loyalty/gift card and sale loyalty for promotions;
* Customer portal: reorder a previous invoice or sales order into the mixed
  cart, and view credit limit/overdue/available credit.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'base', 'mail', 'sale_management', 'crm', 'mass_mailing',
        'loyalty', 'sale_loyalty', 'vuma_retail_ops',
        'vuma_customer_portal', 'website_sale',
    ],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'views/views.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': True,
}
