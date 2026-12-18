# -*- coding: utf-8 -*-
"""Configurable label designs and EAN-13 helpers for product labels."""
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


LABEL_TYPE_SELECTION = [
    ('shelf', 'Shelf Label'),
    ('stock', 'Stock Label'),
    ('shelf_talker', 'Shelf Talker'),
    ('price', 'Price Label'),
    ('promo', 'Promotion Label'),
    ('barcode', 'Barcode Label'),
]

DEFAULT_DESIGN_VALUES = {
    'code': 'default',
    'width_mm': 75.0,
    'height_mm': 50.0,
    'columns_per_row': 3,
    'padding_mm': 3.0,
    'border_width_mm': 0.25,
    'border_radius_mm': 1.0,
    'barcode_symbology': 'auto',
    'barcode_height_mm': 12.0,
    'font_product_pt': 10.0,
    'font_name_pt': 8.0,
    'font_price_pt': 16.0,
    'font_small_pt': 6.0,
    'show_product_name': True,
    'show_label_name': True,
    'show_price': True,
    'show_barcode': True,
    'show_barcode_text': True,
    'show_department': True,
    'show_notes': True,
    'border': True,
}


class VumaProductLabelDesign(models.Model):
    """A reusable visual design for a printed shelf / stock label."""

    _name = 'vuma.product.label.design'
    _description = 'Product Label Design'
    _order = 'sequence, id'
    _rec_name = 'name'

    name = fields.Char(string='Design Name', required=True, translate=True)
    code = fields.Char(
        string='Code', required=True, index=True,
        help='Stable key referenced by label types and imports, for example '
             'stock or shelf_talker.')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Company', index=True,
        help='Leave empty for a design shared by all companies.')
    label_type = fields.Selection(
        LABEL_TYPE_SELECTION, string='Default Label Type', default='shelf',
        required=True,
        help='New labels of this type use this design when none is chosen.')
    width_mm = fields.Float(string='Width (mm)', default=75.0, required=True)
    height_mm = fields.Float(string='Height (mm)', default=50.0, required=True)
    columns_per_row = fields.Integer(string='Labels Per Row', default=3,
                                     required=True)
    padding_mm = fields.Float(string='Inner Padding (mm)', default=3.0)
    border_width_mm = fields.Float(string='Border Width (mm)', default=0.25)
    border_radius_mm = fields.Float(string='Corner Radius (mm)', default=1.0)
    border = fields.Boolean(string='Print Border', default=True)
    background_color = fields.Char(string='Background', default='#ffffff')
    text_color = fields.Char(string='Text Colour', default='#111111')
    border_color = fields.Char(string='Border Colour', default='#333333')
    barcode_symbology = fields.Selection([
        ('auto', 'Automatic'),
        ('ean13', 'EAN-13'),
        ('code128', 'Code 128 (Automatic)'),
    ], string='Barcode Symbology', default='auto', required=True,
        help='EAN-13 normalises a 12-digit barcode by adding its check digit; '
             'barcodes that cannot form a valid EAN-13 fall back to automatic.')
    barcode_height_mm = fields.Float(string='Barcode Height (mm)', default=12.0)
    font_product_pt = fields.Float(string='Product Font (pt)', default=10.0)
    font_name_pt = fields.Float(string='Label Font (pt)', default=8.0)
    font_price_pt = fields.Float(string='Price Font (pt)', default=16.0)
    font_small_pt = fields.Float(string='Small Font (pt)', default=6.0)
    show_product_name = fields.Boolean(string='Show Product Name', default=True)
    show_label_name = fields.Boolean(string='Show Label Text', default=True)
    show_price = fields.Boolean(string='Show Price', default=True)
    show_barcode = fields.Boolean(string='Show Barcode', default=True)
    show_barcode_text = fields.Boolean(string='Show Barcode Number', default=True)
    show_department = fields.Boolean(string='Show Department', default=True)
    show_notes = fields.Boolean(string='Show Notes', default=True)
    note = fields.Text(string='Description')

    _code_uniq = models.Constraint(
        'unique(code)',
        'A label design code can only be used once.')

    @api.constrains('width_mm', 'height_mm', 'columns_per_row',
                    'padding_mm', 'border_width_mm', 'barcode_height_mm')
    def _check_vuma_label_design_dimensions(self):
        for design in self:
            if design.width_mm < 20 or design.height_mm < 15:
                raise ValidationError(
                    'A label design must be at least 20 mm wide and 15 mm high.')
            if design.columns_per_row < 1 or design.columns_per_row > 8:
                raise ValidationError(
                    'Labels per row must be between 1 and 8.')
            if design.padding_mm < 0 or design.border_width_mm < 0 \
                    or design.barcode_height_mm < 0:
                raise ValidationError('Label dimensions cannot be negative.')

    @api.model
    def _vuma_default_values(self):
        """Fallback layout values when no design record is configured."""
        values = dict(DEFAULT_DESIGN_VALUES)
        values.update({
            'background_color': '#ffffff',
            'text_color': '#111111',
            'border_color': '#333333',
        })
        return values

    @api.model
    def _vuma_design_for_type(self, label_type):
        """Return the active design configured for a label type."""
        design = self.search([
            ('label_type', '=', label_type),
            ('active', '=', True),
        ], order='sequence, id', limit=1)
        if not design and label_type in ('shelf', 'price', 'promo', 'barcode'):
            design = self.search([
                ('code', '=', label_type),
                ('active', '=', True),
            ], order='sequence, id', limit=1)
        return design

    @api.model
    def _vuma_normalize_ean13(self, raw):
        """Return a valid 13-digit EAN-13 for a 12/13 digit input, else ''.

        A 12-digit payload gets its EAN-13 check digit appended.  A 13-digit
        value keeps its digits when the check digit is already correct and
        has the check digit recalculated when it is not, so an exported code
        with a stale check digit still prints a scannable symbol.
        """
        digits = re.sub(r'\D', '', str(raw or ''))
        if len(digits) in (12, 13):
            payload = digits[:12]
            total = sum(
                int(digit) * (1 if index % 2 == 0 else 3)
                for index, digit in enumerate(payload))
            check = (10 - total % 10) % 10
            return payload + str(check)
        return ''
