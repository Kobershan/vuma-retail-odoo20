# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import UserError


class PosConfig(models.Model):
    _inherit = 'pos.config'

    @api.model_create_multi
    def create(self, vals_list):
        """Every till is born with the retail discount policy."""
        for vals in vals_list:
            vals['manual_discount'] = False
            vals['module_pos_discount'] = False
            vals['restrict_price_control'] = True
        return super().create(vals_list)

    def write(self, vals):
        """Never let a settings save quietly switch the policy back on."""
        if vals.get('manual_discount'):
            raise UserError(_(
                'Manual line discounts are disabled by the Vuma POS discount '
                'policy. Configure a pricelist rule or a promotion for a '
                'special instead.'
            ))
        if vals.get('module_pos_discount'):
            raise UserError(_(
                'Manual global discounts are disabled by the Vuma POS '
                'discount policy. Configure a pricelist rule or a promotion '
                'for a special instead.'
            ))
        if vals.get('restrict_price_control') is False:
            raise UserError(_(
                'Price control cannot be switched off: only POS managers may '
                'change a product price at the till.'
            ))
        return super().write(vals)
