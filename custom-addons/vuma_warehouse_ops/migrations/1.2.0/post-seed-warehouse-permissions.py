# -*- coding: utf-8 -*-
"""Seed per-user warehouse app permissions on upgrade to 1.2.0.

Existing Warehouse Staff keep the apps they had before; every other internal
user starts with all four switches off until a manager ticks them on.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    created = env['vuma.warehouse.permission'].sudo()._vuma_sync_users()
    _logger.info(
        'Vuma app permissions: seeded %s rows during the 1.2.0 upgrade',
        created)
