# -*- coding: utf-8 -*-


def post_init_hook(env):
    """Apply the discount policy to every till that already exists."""
    configs = env['pos.config'].search([])
    if configs:
        configs.write({
            'manual_discount': False,
            'module_pos_discount': False,
            'restrict_price_control': True,
        })
