# -*- coding: utf-8 -*-
"""The other company's tenders on a mixed till.

The split pays the foreign half with that company's own payment method --
a twin of the till's cash/bank methods that is deliberately *not* linked
to any ``pos.config`` (so the payment screen never offers it to the
cashier). The core constraint only accepts methods linked to the
session's config, so a mixed till also accepts the trading companies'
methods: the twins are used on purpose, by the split itself, and nowhere
else.
"""
from odoo import _, api, models
from odoo.exceptions import ValidationError


class PosPayment(models.Model):
    _inherit = 'pos.payment'

    @api.constrains('payment_method_id')
    def _check_payment_method_id(self):
        for payment in self:
            config = payment.session_id.config_id
            method = payment.payment_method_id
            if method in config.payment_method_ids:
                continue
            if (config.vuma_mixed_basket
                    and method.company_id in config._vuma_trading_companies()):
                continue
            raise ValidationError(_(
                'The payment method selected is not allowed in the config of '
                'the POS session.'))
