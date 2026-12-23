# -*- coding: utf-8 -*-
{
    'name': 'Vuma Platform, Integration & Governance',
    'version': '1.0.0',
    'category': 'Hidden/Tools',
    'summary': 'Outbound webhooks with retry/dead-letter, AP document intake, '
               'mobile device registry and push queue, POPIA privacy requests '
               'and data map, duplicate/data-quality scanning and partner '
               'merge workflow, approval delegation, security/MFA audit, '
               'and system health alerts.',
    'description': """
Vuma Platform, Integration & Governance
=======================================

* Webhook endpoints per event (invoice, bill, payment, shipment) with HMAC
  signatures, delivery log, retry backoff and dead-letter visibility;
* Accounts-payable document intake that turns an uploaded PDF/image into a
  draft supplier bill;
* Mobile device registry (push token, app version, last seen, remote wipe
  flag) and push notification queue with cron retry;
* POPIA data-subject access/correction/deletion/portability requests with
  data export and anonymisation, plus a processing-activity register;
* Data-quality scan (duplicate partners/products) and an approved partner
  merge workflow using Odoo's merge engine;
* Approval delegation register;
* Security audit (MFA/TOTP coverage, SSO and password policy modules) and
  system health alerts.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': [
        'base', 'mail', 'web', 'vuma_retail_ops', 'auth_oauth', 'auth_totp',
        'auth_password_policy', 'auth_timeout',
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
