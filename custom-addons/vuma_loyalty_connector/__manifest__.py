{
    'name': 'Vuma Loyalty Connector',
    'version': '1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Connect Vuma Retail to the separate Vuma Loyalty multi-tenant service.',
    'description': """
Vuma Loyalty Connector
======================

This addon is only the Vuma Retail side of the integration. Vuma Loyalty is a
separate multi-tenant business and service; it is not installed or hosted as
part of Vuma Retail.

The connector:

* stores one API connection per Vuma Loyalty store tenant (base URL + tenant
  API key), linked to a company and optionally a website or till;
* resolves and quotes members against the external Vuma Loyalty API;
* redeems points at the POS, on the website cart and on sale orders;
* sends earning events for POS orders, website orders and posted account
  invoices;
* sends refund, credit-note and cancellation reversals;
* queues failed earning/reversal calls in an outbox for retry.

No loyalty balances, wallets, tiers or subscription plans are stored in Vuma
Retail: the Vuma Loyalty service is the single source of truth.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'account',
        'sale_management',
        'point_of_sale',
        'website_sale',
    ],
    'data': [
        'security/vuma_loyalty_connector_security.xml',
        'security/ir.access.csv',
        'data/product_data.xml',
        'views/connection_views.xml',
        'views/outbox_views.xml',
        'views/pos_config_views.xml',
        'views/website_views.xml',
        'views/sale_order_views.xml',
        'wizard/redeem_wizard_views.xml',
        'data/ir_cron.xml',
        'views/website_templates.xml',
        'views/menus.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'vuma_loyalty_connector/static/src/**/*',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
