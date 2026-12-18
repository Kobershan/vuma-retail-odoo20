# -*- coding: utf-8 -*-
from . import controllers, models  # noqa: F401
from odoo.addons.payment import reset_payment_provider, setup_provider


def post_init_hook(env):
    setup_provider(env, "tj")


def uninstall_hook(env):
    reset_payment_provider(env, "tj")
