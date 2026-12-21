# -*- coding: utf-8 -*-
{
    "name": "Vuma Warehouse Operations",
    "version": "1.2.0",
    "category": "Inventory/Warehouse",
    "summary": "Receiving damage evidence, supplier returns, credit/refund "
               "requests, warehouse office screens and mobile API.",
    "description": """
Vuma Warehouse Operations
=========================

* Receiving issues with mandatory photos, quarantine and supplier returns;
* Purchase order and supplier invoice evidence;
* Credit (account supplier) or refund (cash supplier) request on return;
* Warehouse office menus for tablets and desktops;
* Mobile API for receiving, picking, dispatch and stock takes.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": [
        "base",
        "web",
        "mail",
        "stock",
        "purchase_stock",
        "account",
        "vuma_retail_ops",
        "vuma_picking_slip",
        "vuma_mobile_api",
    ],
    "data": [
        "security/security.xml",
        "security/ir.access.csv",
        "data/ir_sequence.xml",
        "views/warehouse_views.xml",
        "views/menus.xml",
        "views/permissions_views.xml",
        "report/report.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "vuma_warehouse_ops/static/src/scss/warehouse.scss",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
}
