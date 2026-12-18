# -*- coding: utf-8 -*-
{
    "name": "Vuma Mobile API",
    "version": "1.1.0",
    "category": "Sales/Retail",
    "summary": "Secure sync API for the Vuma Retail Android tablet and phone app.",
    "description": """
Vuma Mobile API
===============

The Android app downloads a read-only working set while it has signal:

* products, variants and pack sizes;
* COD / Account / Intercompany prices;
* stock on hand per company and warehouse;
* customers, contacts, credit limits, overdue balances and recent documents;
* open and recent quotations, invoices and deliveries.

Field actions (quotations created offline) are queued on the tablet and are
replayed idempotently.  The server stays authoritative for prices, credit and
stock; the app never writes stock or customer master data directly.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": [
        "base",
        "web",
        "sale_management",
        "stock",
        "account",
        "vuma_retail_ops",
        "vuma_credit_hold",
    ],
    "data": [
        "security/ir.access.csv",
        "views/mobile_order_views.xml",
    ],
    "installable": True,
    "application": False,
}
