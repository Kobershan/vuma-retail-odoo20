# -*- coding: utf-8 -*-
"""Let a mixed till load the other company's taxes too.

Both halves of a mixed basket are invoiced in their own company with their
own taxes, so the tax records of the other trading company have to reach
the till as well.
"""
from odoo import api, models
from odoo.fields import Domain


class AccountTax(models.Model):
    _inherit = 'account.tax'

    @api.model
    def _load_pos_data_domain(self, data):
        domain = super()._load_pos_data_domain(data)
        config = data['pos.config']
        if not config.vuma_mixed_basket:
            return domain
        other = config._vuma_other_trading_company()
        if not other:
            return domain
        return Domain.OR([domain, self._check_company_domain(other)])
