# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import ValidationError


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def _vuma_discount_is_configured_special(self):
        """Whether this line's discount comes from something we allow.

        The POS has no manual discounts, but these are not manual markdowns:

        * a global-discount product line (``pos_discount``);
        * a loyalty/promotion reward line (``pos_loyalty``);
        * a line paying an existing sale order (``pos_sale``);
        * a refund line that mirrors a previously agreed line.
        """
        self.ensure_one()
        config = self.order_id.config_id
        if ('discount_product_id' in config._fields
                and config.discount_product_id
                and self.product_id == config.discount_product_id):
            return True
        if 'is_reward_line' in self._fields and self.is_reward_line:
            return True
        if 'sale_order_line_id' in self._fields and self.sale_order_line_id:
            return True
        if self.refunded_orderline_id:
            return True
        return False

    @api.constrains('discount', 'product_id', 'order_id', 'refunded_orderline_id')
    def _check_vuma_no_manual_discount(self):
        for line in self:
            if not line.discount:
                continue
            if line._vuma_discount_is_configured_special():
                continue
            raise ValidationError(_(
                'Manual discounts are not allowed at the Point of Sale. '
                'Configure the special as a pricelist rule or a promotion, '
                'or ask a POS manager to set the price.'
            ))
