# -*- coding: utf-8 -*-
"""Backfill the pack-size pricing table on existing pack rows (2.4.0).

Each pack row now carries the retail-price-calculator figures: landed cost,
gross profit %, markup %, markup value, new selling prices and the active
price.  Existing rows only have the old active price, so derive the figures
from that price where one was set; rows that use the item's fallback price
start from the item's markup % without overwriting the zero fallback.
"""
import logging

from odoo import SUPERUSER_ID, api
from odoo.tools import float_compare

from odoo.addons.vuma_retail_ops.models.pack_sizes import (
    PACK_PRICING_FIELDS,
    PACK_SOLVE_CONTEXT_KEY,
)

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    PackLine = env['vuma.product.pack.line'].with_context(
        vuma_pack_sync=False)
    count = 0
    for line in PackLine.search([]):
        template = line.template_id
        if not template:
            continue
        if any(line[name] for name in PACK_PRICING_FIELDS):
            continue
        if float_compare(line.price or 0.0, 0.0, precision_digits=6) > 0:
            driver = (
                'vuma_selling_inc_vat'
                if template._vuma_price_includes_vat()
                else 'vuma_selling_ex_vat')
            line.with_context(**{
                PACK_SOLVE_CONTEXT_KEY: True,
            }).write({
                'vuma_pricing_driver': driver,
                driver: line.price,
            })
            line._vuma_solve_pack_pricing(driver=driver)
        else:
            line.with_context(**{
                PACK_SOLVE_CONTEXT_KEY: True,
            }).write({
                'vuma_pricing_driver': 'vuma_markup_percent',
                'vuma_markup_percent': template.vuma_markup_percent or 0.0,
            })
            line._vuma_solve_pack_pricing(driver='vuma_markup_percent')
        count += 1
    if count:
        _logger.info(
            'Vuma pack sizes: filled pricing table on %s existing pack rows '
            'during the 2.4.0 upgrade', count)
