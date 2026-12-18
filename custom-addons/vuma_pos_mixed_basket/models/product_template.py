# -*- coding: utf-8 -*-
"""Let a mixed till load the other company's products too.

``product.template`` is restricted to the till's own company by
``_check_company_domain``; without this override the cashier could not even
see -- let alone scan -- the goods that belong to the other trading
company.
"""
from odoo import api, models
from odoo.fields import Domain


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model
    def _load_pos_data_domain(self, data):
        domain = super()._load_pos_data_domain(data)
        config = data['pos.config']
        if not config.vuma_mixed_basket:
            return domain
        other = config._vuma_other_trading_company()
        if not other:
            return domain
        other_domain = [
            *self._check_company_domain(other),
            ('available_in_pos', '=', True),
            ('sale_ok', '=', True),
        ]
        if config.limit_categories:
            other_domain += [('pos_categ_ids', 'in', config.iface_available_categ_ids.ids)]
        return Domain.OR([domain, other_domain])
