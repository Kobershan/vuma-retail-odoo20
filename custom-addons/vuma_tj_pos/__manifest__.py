# -*- coding: utf-8 -*-
{
    "name": "Transaction Junction POS",
    "version": "1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Transaction Junction (Junction@POS) card payments at the till.",
    "description": """
Transaction Junction card payments inside the point of sale.

* Registers ``Transaction Junction`` as a PoS terminal payment provider.
* Sends the amount to the Junction@POS service (``POST /card``) in minor
  units (cents) and treats ``response_code == "00"`` as approved.
* Stores the terminal's answer on the payment method for audit, and the
  approval reference on the payment line of the order.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "data": [
        "views/pos_payment_method_views.xml",
    ],
    "assets": {
        "point_of_sale.payment_terminals": [
            "vuma_tj_pos/static/src/**/*",
        ],
    },
}
