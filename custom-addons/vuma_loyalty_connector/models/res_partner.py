# -*- coding: utf-8 -*-
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_birthday = fields.Date(
        string='Loyalty Birthday',
        help="Sent to Vuma Loyalty with the customer's membership so the "
             "external service can apply birthday bonuses.")
