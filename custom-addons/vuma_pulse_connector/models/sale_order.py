# -*- coding: utf-8 -*-
from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    vuma_pulse_order_id = fields.Char(
        string='Vuma Pulse Order ID', copy=False, index=True, readonly=True,
        help="Identifier of the customer's order in the Vuma Pulse shop.")
    vuma_pulse_payment_mode = fields.Selection(
        [('account', 'On Account'), ('cod', 'Cash on Delivery')],
        string='Vuma Pulse Payment', copy=False, readonly=True)
    vuma_pulse_last_status = fields.Char(
        string='Vuma Pulse Last Status Pushed', copy=False, readonly=True)
