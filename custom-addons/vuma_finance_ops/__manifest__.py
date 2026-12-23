# -*- coding: utf-8 -*-
{
    'name': 'Vuma Finance Close & Treasury',
    'version': '1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Accruals and prepayments, intercompany recharges, group '
               'consolidation, bank coding rules, month-end close checklist, '
               'fixed asset tax/impairment/disposal, budget variance, dunning '
               'automation, payment plans, treasury facilities, FX exposure '
               'and GRNI report.',
    'description': """
Vuma Finance Close & Treasury
=============================

* Accruals, prepayments and deferred income with monthly schedules posted to
  the general ledger;
* Intercompany recharge invoices/bills posted in both companies;
* Group consolidation across companies with intercompany eliminations;
* Bank coding rules applied during the CSV bank import;
* Month-end close checklist with blockers;
* Fixed asset enhancements: tax wear-and-tear, impairment and disposal posting;
* Budget variance report against an alert threshold;
* Automated dunning cadence by days overdue;
* Customer payment plans with instalment schedules;
* Treasury facility register;
* Foreign currency exposure and GRNI (goods received not invoiced) reports.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'account', 'purchase_stock', 'vuma_retail_ops'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'data/ir_cron.xml',
        'data/close_template_data.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
