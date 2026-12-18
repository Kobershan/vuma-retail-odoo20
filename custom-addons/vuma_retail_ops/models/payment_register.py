# -*- coding: utf-8 -*-
"""Vuma settlement discounts on top of the standard bank reconciliation.

Odoo only marks a write-off for a payment difference when the difference comes
from an early payment discount granted by the supplier payment terms
(``early_payment_discount_mode``).  A negotiated / supplier settlement discount
is not part of the payment term machinery, so the payment run marks the wizard
with this context key and forces the write-off behaviour on purpose.
"""
from odoo import api, models


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    @api.depends('early_payment_discount_mode')
    def _compute_payment_difference_handling(self):
        if self.env.context.get('vuma_settlement_discount'):
            # The payment run asked us to settle a negotiated discount: the
            # difference between what is paid and what is owed is a discount,
            # never an open balance.
            for wizard in self:
                wizard.payment_difference_handling = (
                    'reconcile' if wizard.can_edit_wizard else False)
            return
        return super()._compute_payment_difference_handling()
