# -*- coding: utf-8 -*-
"""Give existing customers the COD and Account price lists on 2.1.0.

A new partner picks the two lists up from the field default; this backfills
the customer profiles that already exist so nobody opens one and finds the
lists missing.  Intercompany is deliberately not added -- it stays reserved
for partners carrying the Intercompany tag.  The seeding is idempotent:
partners that already carry any price list are left alone.
"""
import logging

from odoo import Command, SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

DEFAULT_LISTS = (
    'vuma_retail_ops.price_list_cod',
    'vuma_retail_ops.price_list_account',
)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    ids = []
    for xmlid in DEFAULT_LISTS:
        record = env.ref(xmlid, raise_if_not_found=False)
        if record:
            ids.append(record.id)
    if len(ids) != len(DEFAULT_LISTS):
        return
    partners = env['res.partner'].search([
        ('customer_rank', '>', 0),
        ('vuma_allowed_price_list_ids', '=', False),
    ])
    if not partners:
        return
    partners.write({
        'vuma_allowed_price_list_ids': [Command.set(ids)],
    })
    _logger.info(
        'Vuma price lists: seeded %s customers with COD and Account during '
        'the 2.1.0 upgrade', len(partners))
