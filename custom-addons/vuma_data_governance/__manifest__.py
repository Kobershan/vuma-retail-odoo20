# -*- coding: utf-8 -*-
{
    'name': 'Vuma Data Governance & Sector Storage Rules',
    'version': '1.0.0',
    'category': 'Tools/Governance',
    'summary': 'Jurisdiction and sector data storage rules (financial, '
               'health, pharmaceutical, retail), company compliance profiles, '
               'strictest-rule resolution, legal holds, retention scans and '
               'disposal audit evidence, storage control audits.',
    'description': """
Vuma Data Governance & Sector Storage Rules
===========================================

* Regime register: jurisdiction, sector, regulator, law reference, version;
* Data categories (personal, financial, health, pharma/GxP, retail, card,
  CCTV, employee, marketing consent, POD);
* Company compliance profiles linking each company to one or more sectors and
  regimes; jurisdictional baseline regimes apply automatically;
* Storage rules per category and regime: retention period, trigger, action
  (delete / anonymise / archive / retain), encryption, access level,
  residency region, immutability, backup retention, early-disposal block;
* Rule resolution takes the strictest requirement across applicable rules, so
  a company override can only strengthen, never weaken, a mandatory rule;
* Legal holds block disposal/anonymisation;
* Retention run: scan due records, approve, execute disposal/anonymise/archive,
  export disposal evidence CSV;
* Storage control audit compares each approved rule with the company's
  configured encryption, region, backup immutability and retention settings;
* South African starter pack (POPIA baseline, FICA/FAIS, HPCSA/NHA,
  SAHPRA/GxP, Retail/CPA/Tax/PCI) seeded as draft rules awaiting legal sign-off.
""",
    'author': 'Vuma Retail',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'hr', 'account', 'stock', 'vuma_retail_ops', 'vuma_platform_ops'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence.xml',
        'data/ir_cron.xml',
        'data/governance_seed.xml',
        'views/views.xml',
    ],
    'installable': True,
    'application': True,
}
