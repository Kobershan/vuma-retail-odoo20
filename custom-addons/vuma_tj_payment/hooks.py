# -*- coding: utf-8 -*-
"""Uninstall hook shim; the Odoo hooks live on the package module."""
from . import post_init_hook, uninstall_hook  # noqa: F401
