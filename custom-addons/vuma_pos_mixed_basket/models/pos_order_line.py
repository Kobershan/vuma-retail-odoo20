# -*- coding: utf-8 -*-
"""Which company's stock a POS line draws from.

The POS has no "source company" picker like the quotation flow, so the
answer is resolved from the data at payment time (see
``pos.order._vuma_apply_source_companies``) and stored here so both slips,
the pickings and the invoices can show and book it.
"""
from odoo import api, fields, models


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    vuma_source_company_id = fields.Many2one(
        'res.company',
        string='Stock Source',
        index=True,
        copy=False,
        help="Company whose stock this line draws from. Resolved when the "
             "basket is paid: the owning company of the product first, then "
             "the trading company that actually holds stock, then the till's "
             "own company.",
    )

    @api.model
    def _load_pos_data_fields(self, config):
        fields = super()._load_pos_data_fields(config)
        fields.append('vuma_source_company_id')
        return fields

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------
    def _vuma_pos_source_company(self, trading, till_company, holders):
        """Pick the company whose stock this line should draw from.

        :param trading: the two trading companies (Trade Rite, Siyaya DC).
        :param till_company: the company running the till.
        :param holders: trading-company recordset already known to hold
            stock of this line's product (may be empty).
        :returns: a company from ``trading`` or ``till_company``; the split
            only ever produces orders of those companies.
        """
        self.ensure_one()
        product = self.product_id
        if not product or not till_company:
            return till_company

        # A company-owned product is always sourced from its owner.
        owner = product.company_id
        if owner and owner in trading:
            return owner

        candidates = trading & (holders or self.env['res.company'].sudo())
        if not candidates:
            # Nobody we can book with holds it: keep it on the till.
            return till_company
        if till_company in candidates:
            return till_company
        other = candidates - till_company
        return other[:1] or till_company
