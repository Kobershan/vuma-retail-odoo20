# -*- coding: utf-8 -*-
{
    "name": "Vuma SARS Returns & Filing",
    "version": "1.0.0",
    "category": "Accounting/Localizations",
    "summary": "SARS VAT201, EMP201, EMP501, IRP6, ITR14 and CIPC "
               "filing register with deadlines and evidence.",
    "description": """
Vuma SARS Returns & Filing
==========================

A South African filing office for Vuma:

* VAT201 return calculated from the posted ledger into SARS boxes;
* EMP201 monthly employer declarations (PAYE, UIF, SDL);
* EMP501 annual employer reconciliation;
* IRP6 provisional tax, ITR14 company income tax and CIPC annual return;
* generate a full year SARS filing calendar with due dates;
* prepare, review, file (with SARS reference and evidence), and mark paid;
* printable SARS submission worksheet and CSV export;
* automates the finance/owner sign-off and audit trail.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": [
        "base",
        "web",
        "mail",
        "account",
        "vuma_retail_ops",
    ],
    "data": [
        "security/ir.access.csv",
        "data/ir_sequence.xml",
        "views/sars_views.xml",
        "views/sars_wizard_views.xml",
        "views/sars_submit_views.xml",
        "views/tax_period_views.xml",
        "report/sars_report.xml",
    ],
    "installable": True,
    "application": True,
}
