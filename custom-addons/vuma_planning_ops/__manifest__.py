# -*- coding: utf-8 -*-
{
    'name': 'Vuma Planning, Replenishment & Warehouse',
    'version': '1.0.0',
    'category': 'Inventory/Planning',
    'summary': 'Demand forecasting, replenishment proposals (purchase and '
               'store transfers), repack/bulk-break orders, stock ageing, '
               'bin slotting and putaway, pallet control and route '
               'optimisation.',
    'description': """
Vuma Planning, Replenishment & Warehouse
========================================

* History-based demand forecast per warehouse with seasonality factor;
* Replenishment run proposing purchase orders or warehouse/store transfers
  from forecast, min/max orderpoints, stock on hand, incoming and safety stock;
* Repack / bulk-break order that consumes source stock and produces finished
  pack stock through the production virtual location with yield loss and cost;
* Stock ageing and slow-moving report;
* Bin slotting fields on locations, custom putaway rules and picking putaway;
* Pallet control on standard packages;
* Nearest-neighbour route stop optimisation for route plans.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'stock', 'purchase_stock', 'mrp', 'fleet', 'vuma_retail_ops'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'data/ir_cron.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
