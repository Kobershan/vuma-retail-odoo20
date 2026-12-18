# -*- coding: utf-8 -*-
"""Cash drawer control with two companies' money in it.

A mixed basket is invoiced per company, so each company's cash settles on
its own invoice from its own cash journal -- except the change the till
hands back, which stays with the till company's order. The session
statement therefore only ever holds the till company's cash, while the
drawer physically holds both.

Without the two overrides below the closing screen would promise less cash
than the drawer contains and book the foreign company's cash as a profit
difference of the till's company.
"""
from odoo import models
from odoo.tools import float_is_zero


class PosSession(models.Model):
    _inherit = 'pos.session'

    # ------------------------------------------------------------------
    # Both companies visible for the whole life of the till
    # ------------------------------------------------------------------
    def load_data(self, local_data={}):
        """Load products, taxes and orders with both companies in scope.

        The till's own context only holds its company, which hides the
        other company's records behind the multi-company rules.
        """
        self = self.with_context(self.config_id._vuma_company_context())
        return super().load_data(local_data)

    def close_session_from_ui(self, payment_method_closing={}):
        """Close the drawer knowing about both companies' orders too."""
        self = self.with_context(self.config_id._vuma_company_context())
        return super().close_session_from_ui(payment_method_closing)

    # ------------------------------------------------------------------
    # What the drawer really holds
    # ------------------------------------------------------------------
    def _vuma_foreign_orders(self):
        """The session's orders booked on another company."""
        self.ensure_one()
        return self.sudo().get_session_orders().filtered(
            lambda order: order.company_id != self.company_id)

    def _vuma_foreign_cash_payments(self):
        """Cash handed over for goods booked on another company's order."""
        self.ensure_one()
        return self._vuma_foreign_orders().payment_ids.filtered(
            lambda payment: payment.payment_method_id.type == 'cash')

    # ------------------------------------------------------------------
    # Closing control screen
    # ------------------------------------------------------------------
    def get_closing_control_data(self):
        self = self.with_context(self.config_id._vuma_company_context())
        data = super().get_closing_control_data()
        foreign_orders = self._vuma_foreign_orders()
        if not foreign_orders:
            return data
        currency = self.currency_id

        # The other company's cash is in the drawer but not in this
        # statement (it settles on that company's own invoice), so it has
        # to be promised on top of what the till company collected.
        foreign_cash = sum(self._vuma_foreign_cash_payments().mapped('amount'))
        cash_details = data.get('default_cash_details')
        if cash_details and not float_is_zero(foreign_cash, precision_rounding=currency.rounding):
            cash_details['payment_amount'] = currency.round(
                cash_details.get('payment_amount', 0) + foreign_cash)
            cash_details['amount'] = currency.round(
                cash_details.get('amount', 0) + foreign_cash)

        # Show the other company's non-cash tenders too, so the closing
        # screen still totals every cent taken at the till. They are
        # already settled on their own invoices, so no difference is ever
        # booked for them.
        listed = {entry['id'] for entry in data.get('non_cash_payment_methods', [])}
        foreign_payments = foreign_orders.payment_ids
        for method in foreign_payments.payment_method_id.filtered(
                lambda pm: pm.type != 'cash'):
            if method.id in listed:
                continue
            payments = foreign_payments.filtered(
                lambda payment: payment.payment_method_id == method)
            data.setdefault('non_cash_payment_methods', []).append({
                'name': method.name,
                'amount': currency.round(sum(payments.mapped('amount'))),
                'number': len(payments),
                'id': method.id,
                'type': method.type,
            })
        return data

    # ------------------------------------------------------------------
    # Opening / closing of the drawer count
    # ------------------------------------------------------------------
    def _handle_cash_statement_entries(self, payment_method_closing=None):
        """Keep the other company's cash out of this statement's difference.

        The counted drawer contains both companies' cash, but the statement
        only contains the till company's. Subtracting the foreign cash keeps
        a normal drawer from being booked as a profit difference -- and a
        real shortage from being swallowed by the other company's money.
        """
        payment_method_closing = dict(payment_method_closing or {})
        foreign_cash = sum(self._vuma_foreign_cash_payments().mapped('amount'))
        cash_pm = self.config_id._get_cash_payment_method()
        if foreign_cash and cash_pm:
            for key in (str(cash_pm.id), cash_pm.id):
                if key in payment_method_closing:
                    payment_method_closing[key] = (
                        payment_method_closing[key] or 0) - foreign_cash
        return super()._handle_cash_statement_entries(payment_method_closing)
