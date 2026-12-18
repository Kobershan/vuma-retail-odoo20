# -*- coding: utf-8 -*-
{
    'name': 'Vuma POS Discount Policy',
    'version': '1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'No manual discounts at the till; configured specials still apply.',
    'description': """
Vuma POS Discount Policy
========================

The Point of Sale runs with a simple retail rule:

* cashiers cannot apply a manual line discount;
* cashiers cannot apply a manual global discount;
* cashiers cannot edit a product price (only POS managers may);
* configured specials still work: pricelist rules, loyalty/promotion reward
  lines, discount-product lines from the global-discount module, and sale
  orders paid at the till keep their agreed prices;
* the back-office product/customer maximum-discount caps from
  ``vuma_retail_ops`` are deliberately **not** applied at the till.  The POS
  has its own retail policy; account-specific arrangements do not follow the
  customer into the shop.

The policy is enforced server-side as well as in the UI, so an old cached
till, an offline client or an RPC call cannot slip a manual discount into the
books.
    """,
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['point_of_sale'],
    'data': [],
    'assets': {
        'point_of_sale._assets_pos': [
            'vuma_pos_policy/static/src/**/*.js',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'auto_install': False,
    'application': False,
}
