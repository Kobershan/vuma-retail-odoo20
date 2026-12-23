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
    fax = fields.Char(
        string='Fax',
        help='Fax number imported from the supplier / debtor masterfile.')
    mobile = fields.Char(
        string='Mobile',
        help='Mobile / cellphone number imported from the source system.')
    work_number = fields.Char(
        string='Work Number',
        help='Work / office telephone number imported from the source system.')
    vuma_import_currency = fields.Char(
        string='Imported Currency',
        help='Currency code reported by the source system, kept as a '
             'reference alongside the company-dependent supplier currency.')
    vuma_import_exchange_rate = fields.Float(
        string='Imported Exchange Rate',
        digits=(16, 6),
        help='Exchange rate reported by the source system for the imported '
             'balance. Reference figure only.')
    vuma_pcn_sort = fields.Char(
        string='PCN Sort',
        help='PCN sort value reported by the source system (reference only).')
