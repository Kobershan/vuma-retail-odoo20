# -*- coding: utf-8 -*-
{
    'name': 'Vuma Workforce & Payroll',
    'version': '1.0.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Employment contracts, South African payroll (PAYE/UIF/SDL), '
               'payslips, sales commissions, employee and driver compliance, '
               'training records and shift rosters.',
    'description': """
Vuma Workforce & Payroll
========================

People layer for a full ERP on top of Vuma Retail Operations:

* Employment contracts per company with wage structure and exemptions;
* Payroll periods and payslips with SA PAYE brackets/rebate, UIF and SDL;
* Payroll posting to the general ledger and payment settlement;
* Sales commission rules and lines, pulled into payslips;
* Employee and driver compliance documents (PDP, licence, medical, permits)
  with expiry alerts;
* Training records with certificate expiry;
* Shift rosters.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'base', 'mail', 'hr', 'hr_holidays', 'hr_attendance',
        'account', 'sale_management', 'vuma_retail_ops',
    ],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'data/ir_cron.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
