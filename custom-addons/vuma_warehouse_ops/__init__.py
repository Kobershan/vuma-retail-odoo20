from . import models
from . import controllers


def post_init_hook(env):
    """Seed the app permission table for every existing internal user."""
    env['vuma.warehouse.permission'].sudo()._vuma_sync_users()
