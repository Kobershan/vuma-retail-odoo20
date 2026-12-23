# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vuma_hs_code = fields.Char(string='HS / Tariff Code')
    vuma_country_of_origin_id = fields.Many2one(
        'res.country', string='Country of Origin')
    vuma_ingredients = fields.Text(string='Ingredients')
    vuma_allergens = fields.Char(string='Allergens')
    vuma_storage_temp_min = fields.Float(string='Min Storage Temp (°C)')
    vuma_storage_temp_max = fields.Float(string='Max Storage Temp (°C)')
    vuma_shelf_life_days = fields.Integer(string='Shelf Life (days)')
    vuma_regulatory_notes = fields.Text(string='Regulatory Notes')
