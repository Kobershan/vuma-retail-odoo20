# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    vuma_loyalty_connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Vuma Loyalty Store Tenant',
        domain="[('company_id', '=', company_id)]",
        help="The external Vuma Loyalty store tenant this till talks to. "
             "Leave empty to use the company's first connection.")

    def _vuma_loyalty_get_connection(self):
        self.ensure_one()
        return self.env['vuma.loyalty.connection']._vuma_find_for_pos(self)

    def _get_special_products(self):
        products = super()._get_special_products()
        product = self.env.ref(
            'vuma_loyalty_connector.product_vuma_loyalty_redemption',
            raise_if_not_found=False)
        if product:
            products |= product
        return products

    def _get_special_products_to_archive(self):
        products = super()._get_special_products_to_archive()
        product = self.env.ref(
            'vuma_loyalty_connector.product_vuma_loyalty_redemption',
            raise_if_not_found=False)
        if product:
            products |= product.product_tmpl_id
        return products

    @api.model
    def _load_pos_data_read(self, records, config):
        read_records = super()._load_pos_data_read(records, config)
        if read_records:
            connection = config._vuma_loyalty_get_connection()
            read_records[0]['_vuma_loyalty_enabled'] = bool(connection)
        return read_records
