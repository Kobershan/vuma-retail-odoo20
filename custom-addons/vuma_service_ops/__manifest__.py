# -*- coding: utf-8 -*-
{
    'name': 'Vuma Service, Assets & RMA',
    'version': '1.0.0',
    'category': 'Services/Field Service',
    'summary': 'Customer service tickets with SLA, customer asset register '
               '(fridges, coolers, stands), service/repair jobs and RMA '
               'workflow with credit notes.',
    'description': """
Vuma Service, Assets & RMA
==========================

* Service tickets with channel, category, priority and SLA due date;
* Customer asset register with warranty dates, service history and recovery;
* Service and repair jobs with technician scheduling, labour and parts cost;
* RMA workflow from customer request through inspection and disposition to
  credit note creation.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'stock', 'account', 'sale_management', 'hr', 'vuma_retail_ops'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
