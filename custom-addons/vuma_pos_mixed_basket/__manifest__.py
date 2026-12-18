# -*- coding: utf-8 -*-
{
    'name': 'Vuma POS Mixed Basket',
    'version': '1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'One till, one basket, one total: Trade Rite + Siyaya DC '
               'baskets split into two company sales with two till slips.',
    'description': """
Mixed basket checkout at the Point of Sale
==========================================

One POS session keeps holding a single basket while the till scans goods
belonging to both trading companies (Trade Rite and Siyaya DC):

* every scanned line is checked against the stock of both companies and
  tagged with the company that actually holds it;
* the customer sees ONE total and tenders ONE amount;
* on validation the basket is split server-side into one ``pos.order`` per
  company inside the same session, each paid exactly in full;
* both parts are invoiced in the same pass, each in its own company with
  its own sale journal and its own cash/bank settlement;
* two till slips are printed (one per company) from the receipt printer;
* the cash drawer check still reconciles: the till's cash and the other
  company's cash are both expected in the drawer, but only the till
  company's cash is booked on the session statement.

The feature is switched on per Point of Sale with the *Mixed Basket Till*
flag on the Configuration tab.
    """,
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['point_of_sale', 'pos_stock', 'vuma_multi_tenant'],
    'data': [
        'views/pos_config_view.xml',
        'data/pos_receipt_templates.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'vuma_pos_mixed_basket/static/src/**/*',
        ],
    },
    'installable': True,
    'auto_install': False,
    'application': False,
}
