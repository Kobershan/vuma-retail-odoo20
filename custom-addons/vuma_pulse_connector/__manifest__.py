# -*- coding: utf-8 -*-
{
    'name': 'Vuma Pulse Connector',
    'version': '1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Connect Vuma Retail to the separate Vuma Pulse multistore ordering app.',
    'description': """
Vuma Pulse Connector
====================

This addon is the **Vuma Retail side** of the integration with the separate
Vuma Pulse customer ordering platform. Vuma Pulse is not installed here, has
no tables in the Vuma Retail database and is not a Vuma Retail company.

The connector:

* stores one API connection per Vuma Pulse supplier tenant (base URL + tenant
  API key) linked to a Vuma Retail company;
* pushes the company's warehouses (stores), catalogue, per-warehouse free
  stock, price lists and opted-in customers to Vuma Pulse;
* computes customer-specific shop prices from the customer's assigned price
  list (fixed and percentage rules are pushed as rules; formula or cost-based
  price lists are resolved to fixed variant prices in Vuma Retail);
* pulls pending Vuma Pulse orders into Vuma Retail as confirmed sales orders
  against the customer's price list, warehouse and payment terms (COD or On
  Account), validating stock, credit hold and credit limit first;
* pushes later sales order statuses (confirmed, delivered, invoiced,
  cancelled) back to the customer's order timeline;
* lets a Vuma Retail user create or reset a customer's Vuma Pulse shop login.

No catalogue, customer, price or order copies are kept in Vuma Pulse beyond
what is needed for the shop; Vuma Retail remains the system of record.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'sale_management',
        'stock',
        'account',
    ],
    'data': [
        'security/vuma_pulse_connector_security.xml',
        'security/ir.access.csv',
        'data/ir_cron.xml',
        'views/connection_views.xml',
        'views/res_partner_views.xml',
        'views/sale_order_views.xml',
        'wizard/pulse_credentials_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
