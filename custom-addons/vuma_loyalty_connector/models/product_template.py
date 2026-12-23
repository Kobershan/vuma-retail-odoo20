# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vuma_loyalty_redemption_product = fields.Boolean(
        string='Vuma Loyalty Redemption Line', default=False, copy=False,
        help="Technical service product used for negative redemption lines in "
             "POS and sale orders. Loyalty balances live in the separate "
             "Vuma Loyalty service, not in Vuma Retail.")
