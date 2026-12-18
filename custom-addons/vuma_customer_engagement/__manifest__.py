{
    'name': 'Vuma Customer Engagement',
    'version': '1.0.0',
    'category': 'Sales/Retail',
    'summary': 'Signed customer forms, omnichannel document delivery, damage '
               'upliftments and customer/supplier appointments.',
    'description': """
Customer documents, communication and field appointments
=========================================================

* Versioned digital forms (credit application, acknowledgement of debt) with
  re-signing on amendment and storage in the customer profile plus a local
  server replica.
* One delivery log for statements, invoices, credit notes, signed PODs and
  forms. Email goes to the customer, CCs all document contacts and the account
  representative. WhatsApp requires a verified number and records provider
  delivery receipts.
* Damage reports with mandatory photos from representatives and drivers, and
  an uplift workflow for collecting damaged goods.
* Customer visits and supplier bookings on the calendar with check-in and
  check-out, actual duration and visit-frequency tracking.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'vuma_retail_ops',
        'portal',
        'calendar',
        'stock',
        'account',
    ],
    'data': [
        'security/ir.access.csv',
        'data/form_templates.xml',
        'data/ir_cron.xml',
        'views/partner_views.xml',
        'views/dispatch_views.xml',
        'views/form_views.xml',
        'views/damage_views.xml',
        'views/appointment_views.xml',
        'report/form_report.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': False,
}
