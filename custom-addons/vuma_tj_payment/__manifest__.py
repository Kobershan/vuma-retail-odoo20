# -*- coding: utf-8 -*-
{
    "name": "Transaction Junction Payment",
    "version": "1.0.0",
    "category": "Payment",
    "summary": "Transaction Junction (IMBEKO) gateway: hosted payments, payment links and cross-company reconciliation.",
    "description": """
Transaction Junction payment gateway for Vuma Retail.

* Hosted Payment Page (IMBEKO) sessions via the TJ eCommerce gateway API.
* OAuth 2.0 client-credentials token cache (30 min).
* Webhook + return URL controllers with transaction verification.
* Cross-company card payment records (`vuma.tj.payment`) that allocate one
  customer card charge across invoices of several companies (Trade Rite and
  Siyaya DC) and post the matching `account.payment` per company.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": ["payment", "account", "sale"],
    "data": [
        "security/ir.access.csv",
        "views/payment_provider_views.xml",
        "views/vuma_tj_payment_link_views.xml",
        "views/account_move_views.xml",
        "data/payment_provider_data.xml",
    ],
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
}
