# -*- coding: utf-8 -*-
"""Backfill supplier profiles and discount source on upgrade.

New records get ``vuma_supplier_type = 'direct'`` and their discount source
from the supplier type.  On an upgrade the backfill makes sure existing
suppliers and existing discount options also carry the right values.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE res_partner
           SET vuma_supplier_type = 'direct'
         WHERE supplier_rank > 0
           AND (vuma_supplier_type IS NULL OR vuma_supplier_type = '')
    """)
    cr.execute("""
        UPDATE vuma_supplier_discount_option AS option
           SET source = CASE
                   WHEN partner.vuma_supplier_type = 'buying_group'
                   THEN 'buying_group'
                   ELSE 'direct_supplier'
               END,
               negotiation_level = CASE
                   WHEN partner.vuma_supplier_type = 'buying_group'
                   THEN 'buying_group'
                   ELSE 'salesperson'
               END
          FROM res_partner AS partner
         WHERE option.partner_id = partner.id
    """)
