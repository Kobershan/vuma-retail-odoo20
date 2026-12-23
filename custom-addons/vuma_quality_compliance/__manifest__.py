# -*- coding: utf-8 -*-
{
    'name': 'Vuma Quality & Compliance',
    'version': '1.0.0',
    'category': 'Inventory/Quality',
    'summary': 'QC inspections, non-conformance/CAPA, batch release and '
               'recalls, cold-chain temperature logs, supplier compliance '
               'documents, customs declarations and product compliance data.',
    'description': """
Vuma Quality & Compliance
=========================

* Reusable QC checklists and inspections against receipts, deliveries and lots;
* Batch release state on lots and blocking of held/rejected lots in deliveries;
* Non-conformance reports (NCR) with root cause, CAPA and verification;
* Product/lot recall workflow that traces affected outbound deliveries;
* Cold-chain temperature devices and excursion logs;
* Supplier compliance register with expiry alerts (BEE, tax clearance, COIDA,
  insurance, halaal, health certificates);
* Customs declaration register linked to purchase receipts;
* Product compliance fields (HS code, origin, ingredients, allergens, storage).
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'stock', 'purchase_stock', 'account', 'product', 'vuma_retail_ops'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'data/ir_cron.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
