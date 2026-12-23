# -*- coding: utf-8 -*-
from odoo import fields, models


class Website(models.Model):
    _inherit = 'website'

    vuma_loyalty_connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Vuma Loyalty Store Tenant',
        domain="[('company_id', '=', company_id)]",
        help="The external Vuma Loyalty store tenant this website talks to. "
             "Leave empty to use the company's first connection.")

    def _vuma_loyalty_get_connection(self):
        self.ensure_one()
        return self.env['vuma.loyalty.connection']._vuma_find_for_website(self)
