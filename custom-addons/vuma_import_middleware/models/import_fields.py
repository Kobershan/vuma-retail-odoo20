# -*- coding: utf-8 -*-
"""Extra fields the import middleware writes to standard Odoo models."""
from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vuma_parent_barcode = fields.Char(
        string='Base Product Code',
        help='Base/pack product code carried over from the source system '
             '(Arch), kept for reference and re-import matching.')


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_import_opening_balance = fields.Float(
        string='Imported Balance',
        digits='Account',
        help='Balance reported by the source system when the debtor list was '
             'imported. Reference figure only — the live balance is calculated '
             'by accounting and cannot be written directly.')
