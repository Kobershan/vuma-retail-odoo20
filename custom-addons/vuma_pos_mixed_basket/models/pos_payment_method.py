# -*- coding: utf-8 -*-
"""Payment methods of the *other* trading company.

The split moves part of a basket to a foreign company's order. That order's
tenders (and the change it may hand back) must be booked on that company's
own cash/bank journals, so each company's drawer and books stay independent.

A twin method is a normal ``pos.payment.method`` owned by the foreign
company. It is never linked to a ``pos.config``: the payment screen only
offers ``config.payment_method_ids``, so the cashier never sees it, while
the split (and the foreign invoice settlement) can still use it.
"""
from odoo import _, api, models
from odoo.exceptions import UserError


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    # ------------------------------------------------------------------
    # Twin methods
    # ------------------------------------------------------------------
    @api.model
    def _vuma_ensure_company_methods(self, company):
        """Create the cash/bank methods ``company`` is missing.

        Methods are created without any config, so they are invisible on the
        payment screen. Returns every method of that company.
        """
        if not company:
            return self.sudo().browse()
        company = company.sudo()
        methods = self.sudo().search([('company_id', '=', company.id)])
        for journal_type in ('cash', 'bank'):
            if methods.filtered(lambda m, t=journal_type: m.type == t):
                continue
            journal = self.env['account.journal'].sudo().with_company(company).search([
                ('type', '=', journal_type),
                ('company_id', '=', company.id),
            ], order='sequence', limit=1)
            if not journal:
                continue
            vals = {
                'name': journal.name,
                'type': journal_type,
                'journal_id': journal.id,
                'company_id': company.id,
            }
            receivable = company.account_default_pos_receivable_account_id
            if receivable:
                vals['receivable_account_id'] = receivable.id
            methods |= self.sudo().create(vals)
        return methods

    @api.model
    def _vuma_twin_method(self, method, company):
        """The method of ``company`` that stands in for ``method``.

        Matching is by type, preferring an identical name so payment labels
        keep reading the same on both slips. ``pay_later`` methods hand over
        no money, so they are kept as-is when the foreign company has none.
        """
        if not company or method.company_id == company:
            return method

        def find():
            candidates = self.sudo().search([
                ('company_id', '=', company.id),
                ('type', '=', method.type),
            ], order='sequence, id')
            return candidates.filtered(lambda m: m.name == method.name) or candidates[:1]

        twin = find()
        if twin:
            return twin
        if method.type == 'pay_later':
            return method

        self._vuma_ensure_company_methods(company)
        twin = find()
        if not twin:
            raise UserError(_(
                "This till cannot take %(type)s for %(company)s: that company "
                "has no %(type)s journal. Create one before selling its goods "
                "at this till.",
                type=method.display_name,
                company=company.display_name,
            ))
        return twin
