# -*- coding: utf-8 -*-
{
    "name": "Vuma Customer Portal",
    "version": "1.0.0",
    "category": "Website",
    "summary": "Customer-facing portal: mixed-company shopping, orders, invoices and online payment.",
    "description": """
Vuma Customer Portal

* Mixed-company shopping cart (Trade Rite + Siyaya DC).
* Checkout creates one sales order per source company.
* Order / invoice viewing and Transaction Junction online payment.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": [
        "vuma_tj_payment",
        "vuma_multi_tenant",
        "sale",
        "account",
        "portal",
        "website",
        "website_sale",
        "payment",
    ],
    "data": [
        "security/ir.access.csv",
        "views/vuma_portal_templates.xml",
    ],
}
