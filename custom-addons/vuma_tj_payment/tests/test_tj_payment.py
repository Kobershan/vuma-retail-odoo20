# -*- coding: utf-8 -*-
"""Tests for the Transaction Junction hosted-payment integration.

The gateway itself is never contacted: every HTTP call is answered by a stub,
so these tests pin down what Odoo sends to TJ and what it does with the answer:

1. the provider is configured for card payments in ZAR only;
2. a merchant reference is alphanumeric and never longer than 25 characters;
3. starting a payment creates a hosted session and parks the payment in
   ``pending``;
4. a gateway response moves the payment through authorized / failed / canceled;
5. a settled payment allocates its amount across the selected invoices and
   posts one payment per company.
"""
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_tj_payment'

SESSION_RESPONSE = {
    'ipgwSId': 'session-abc',
    'transactionId': '123456789',
    'redirectUrl': 'https://uat-pg.transactionjunction.com/pay/session-abc',
}


@tagged('post_install', '-at_install', MODULE)
class TestTJPayment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sale_journal = cls.env['account.journal'].search([
            ('type', '=', 'sale'),
        ], order='id', limit=1)
        if not cls.sale_journal:
            raise AssertionError('this database needs at least one sales journal')
        cls.company = cls.sale_journal.company_id
        cls.provider = cls.env.ref('vuma_tj_payment.payment_provider_tj')
        cls.provider.write({
            'tj_client_id': 'test-client',
            'tj_client_secret': 'test-secret',
            'tj_merchant_id': 'test-merchant',
            # A live-looking token keeps the header builder off the network.
            'tj_access_token': 'test-token',
            'tj_token_expires_at': fields.Datetime.now() + timedelta(hours=1),
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'TJ Test Customer',
            'customer_rank': 1,
            'company_id': False,
        })
        cls.income_account = cls.env['account.account'].search([
            ('company_ids', 'in', cls.company.ids),
            ('account_type', 'in', ('income', 'income_other')),
            ('active', '=', True),
        ], order='id', limit=1)
        if not cls.income_account:
            raise AssertionError('this database needs an income account')

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------
    def _post_invoice(self, amount=100.0):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': fields.Date.context_today(self.env.user),
            'invoice_line_ids': [Command.create({
                'name': 'TJ test line',
                'quantity': 1.0,
                'price_unit': amount,
                'account_id': self.income_account.id,
                'tax_ids': [Command.clear()],
            })],
        })
        invoice.action_post()
        return invoice

    def _new_payment(self, invoice, amount=100.0):
        return self.env['vuma.tj.payment'].create({
            'name': 'TJ Test Payment',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'provider_id': self.provider.id,
            'currency_id': self.company.currency_id.id,
            'amount': amount,
            'invoice_ids': [Command.set(invoice.ids)],
            'merchant_ref': 'VJTJTEST',
        })

    def _patch_session(self, response=None):
        """Answer every gateway call with `response` and record the payloads."""
        calls = []

        def fake_send(provider, method, endpoint, **kwargs):
            calls.append({'method': method, 'endpoint': endpoint, **kwargs})
            return response if response is not None else SESSION_RESPONSE

        return patch.object(type(self.provider), '_send_api_request', new=fake_send), calls

    # ------------------------------------------------------------------
    # Provider configuration
    # ------------------------------------------------------------------
    def test_provider_is_configured_for_card_payments_in_zar(self):
        self.assertEqual(self.provider.code, 'tj')
        self.assertEqual(self.provider._get_default_payment_method_codes(), {'card'})
        currencies = self.provider._get_supported_currencies()
        self.assertEqual(currencies.mapped('name'), ['ZAR'])
        self.assertTrue(
            self.provider.payment_method_ids.filtered(lambda pm: pm.code == 'card'),
            'the TJ provider must offer the card payment method',
        )

    def test_provider_requests_are_built_against_the_gateway(self):
        url = self.provider._build_request_url('ipgw/gateway/v1/sessions')
        self.assertTrue(url.startswith(str(self.provider.tj_base_url)))
        self.assertTrue(url.endswith('/ipgw/gateway/v1/sessions'))
        headers = self.provider._build_request_headers('POST', 'ipgw/gateway/v1/sessions', {})
        self.assertIn('Authorization', headers)

    # ------------------------------------------------------------------
    # Merchant reference
    # ------------------------------------------------------------------
    def test_merchant_ref_is_alphanumeric_and_at_most_25_chars(self):
        invoice = self._post_invoice()
        payment = self._new_payment(invoice)
        payment.name = 'TJ Test Payment #42 (mixed basket) !'
        ref = payment._build_merchant_ref()
        self.assertLessEqual(len(ref), 25)
        self.assertTrue(ref.isalnum(), ref)
        self.assertTrue(ref.startswith('VJ'), ref)

    # ------------------------------------------------------------------
    # Session creation
    # ------------------------------------------------------------------
    def test_start_payment_creates_a_hosted_session(self):
        invoice = self._post_invoice()
        payment = self._new_payment(invoice, amount=250.0)
        patcher, calls = self._patch_session()
        with patcher:
            redirect_url = payment.action_start_payment()

        self.assertEqual(payment.state, 'pending')
        self.assertEqual(payment.tj_session_id, 'session-abc')
        self.assertEqual(payment.tj_transaction_id, '123456789')
        self.assertEqual(redirect_url, SESSION_RESPONSE['redirectUrl'])

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]['endpoint'], 'ipgw/gateway/v1/sessions')
        payload = calls[0]['json']
        self.assertEqual(payload['transaction']['merchantRef'], payment.merchant_ref)
        self.assertEqual(payload['transaction']['amount'], 250.0)

    def test_start_payment_rejects_a_finished_payment(self):
        from odoo.exceptions import ValidationError
        invoice = self._post_invoice()
        payment = self._new_payment(invoice)
        payment.state = 'done'
        with self.assertRaises(ValidationError):
            payment.action_start_payment()

    # ------------------------------------------------------------------
    # Gateway responses
    # ------------------------------------------------------------------
    def test_gateway_response_moves_the_payment_through_its_states(self):
        invoice = self._post_invoice()
        payment = self._new_payment(invoice)

        payment._apply_gateway_response({
            'transactionStatus': 'PAYMENT_AUTHORISED', 'amount': 100.0, 'transactionId': '1',
        })
        self.assertEqual(payment.state, 'authorized')

        payment._apply_gateway_response({
            'transactionStatus': 'PAYMENT_FAILED', 'amount': 100.0, 'transactionId': '1',
        })
        self.assertEqual(payment.state, 'failed')
        self.assertTrue(payment.failure_reason)

        payment._apply_gateway_response({
            'transactionStatus': 'PAYMENT_CANCELLED', 'amount': 100.0, 'transactionId': '1',
        })
        self.assertEqual(payment.state, 'canceled')

    def test_transaction_lookup_status_object_is_accepted(self):
        invoice = self._post_invoice()
        payment = self._new_payment(invoice)
        payment._apply_gateway_response({
            'transactionStatus': {'id': 4, 'name': 'PAYMENT_AUTHORISED'},
            'amount': 100.0,
        })
        self.assertEqual(payment.state, 'authorized')

    def test_settled_payment_reconciles_the_invoice(self):
        invoice = self._post_invoice(amount=100.0)
        self.assertEqual(invoice.amount_residual, 100.0)
        payment = self._new_payment(invoice, amount=100.0)

        patcher, _calls = self._patch_session()
        with patcher:
            payment.action_start_payment()
            payment._apply_gateway_response({
                'transactionStatus': 'PAYMENT_SETTLED',
                'amount': 100.0,
                'transactionId': '123456789',
                'merchantRef': payment.merchant_ref,
            })

        self.assertEqual(payment.state, 'done')
        self.assertTrue(payment.paid_at)
        invoice.invalidate_recordset()
        self.assertEqual(invoice.amount_residual, 0.0)
        self.assertEqual(invoice.payment_state, 'paid')
        self.assertEqual(len(payment.line_ids), 1)
        self.assertEqual(payment.line_ids.amount, 100.0)
        self.assertTrue(
            payment.line_ids.account_payment_id,
            'the allocation must be linked to the posted account payment',
        )

    # ------------------------------------------------------------------
    # Merchant reference generation
    # ------------------------------------------------------------------
    def test_merchant_ref_is_generated_when_the_caller_omits_it(self):
        invoice = self._post_invoice()
        first = self.env["vuma.tj.payment"].create({
            "name": "Portal checkout, batch #1",
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "provider_id": self.provider.id,
            "currency_id": self.company.currency_id.id,
            "amount": 10.0,
            "invoice_ids": [Command.set(invoice.ids)],
        })
        second = self.env["vuma.tj.payment"].create({
            "name": "Portal checkout, batch #1",
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "provider_id": self.provider.id,
            "currency_id": self.company.currency_id.id,
            "amount": 10.0,
            "invoice_ids": [Command.set(invoice.ids)],
        })
        for payment in (first, second):
            self.assertTrue(payment.merchant_ref, "merchant_ref is required, so it must be filled")
            self.assertLessEqual(len(payment.merchant_ref), 25)
            self.assertTrue(payment.merchant_ref.isalnum(), payment.merchant_ref)
            self.assertTrue(payment.merchant_ref.startswith("VJ"))
        self.assertNotEqual(
            first.merchant_ref, second.merchant_ref,
            "two payments with the same name still need distinct references",
        )

    # ------------------------------------------------------------------
    # Payment links
    # ------------------------------------------------------------------
    def _new_link(self, invoice=None):
        vals = {
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "provider_id": self.provider.id,
            "currency_id": self.company.currency_id.id,
            "amount": 100.0,
        }
        if invoice:
            vals["invoice_ids"] = [Command.set(invoice.ids)]
        return self.env["vuma.tj.payment.link"].create(vals)

    def test_payment_link_is_generated_from_its_invoices(self):
        invoice = self._post_invoice(amount=100.0)
        link = self.env["vuma.tj.payment.link"].action_generate(invoice)
        self.assertTrue(link.token)
        self.assertEqual(link.token, link.token.lower(), "tokens are normalised to lowercase")
        self.assertEqual(link.amount, invoice.amount_residual)
        self.assertEqual(link.partner_id, self.partner.commercial_partner_id)
        self.assertIn(invoice, link.invoice_ids)
        self.assertTrue(link.expires_at, "a generated link must expire")
        self.assertEqual(link.state, "draft")

    def test_payment_link_starts_and_resumes_one_payment(self):
        invoice = self._post_invoice(amount=100.0)
        link = self.env["vuma.tj.payment.link"].action_generate(invoice)

        patcher, calls = self._patch_session()
        with patcher:
            url = link.action_create_payment()

        self.assertEqual(url, SESSION_RESPONSE["redirectUrl"])
        self.assertEqual(link.state, "pending")
        self.assertTrue(link.used_at)
        payment = link.payment_id
        self.assertTrue(payment)
        self.assertEqual(payment.state, "pending")
        self.assertEqual(payment.amount, link.amount)
        self.assertTrue(payment.merchant_ref.startswith("VJ"))

        # Opening the link again resumes the same payment instead of piling up
        # half-made charges.
        with patcher:
            link.action_create_payment()
        self.assertEqual(link.payment_id.id, payment.id)
        self.assertEqual(len(calls), 2)

    def test_a_settled_payment_marks_the_link_paid(self):
        invoice = self._post_invoice(amount=100.0)
        link = self.env["vuma.tj.payment.link"].action_generate(invoice)
        patcher, _calls = self._patch_session()
        with patcher:
            link.action_create_payment()
        link.payment_id._apply_gateway_response({
            "transactionStatus": "PAYMENT_SETTLED",
            "amount": 100.0,
            "transactionId": "123456789",
        })
        self.assertEqual(link.payment_id.state, "done")
        self.assertEqual(link.state, "done")

    def test_an_expired_link_is_refused(self):
        invoice = self._post_invoice()
        link = self.env["vuma.tj.payment.link"].action_generate(invoice)
        link.expires_at = fields.Datetime.now() - timedelta(days=1)
        # Plain try/except rather than assertRaises: Odoo's assertRaises rolls
        # back to a savepoint, which would undo the state change we assert on.
        try:
            link.action_create_payment()
        except ValidationError as exc:
            self.assertIn("expired", str(exc).lower(), "refused because: %s" % exc)
        else:
            self.fail("an expired payment link must be refused")
        self.assertEqual(link.state, "expired")

    def test_a_canceled_link_is_refused(self):
        invoice = self._post_invoice()
        link = self.env["vuma.tj.payment.link"].action_generate(invoice)
        link.action_cancel()
        patcher, _calls = self._patch_session()
        with patcher, self.assertRaises(ValidationError):
            link.action_create_payment()

    def test_a_link_without_invoices_is_refused(self):
        link = self._new_link()
        patcher, _calls = self._patch_session()
        with patcher, self.assertRaises(ValidationError):
            link.action_create_payment()

    # ------------------------------------------------------------------
    # Invoice entry point
    # ------------------------------------------------------------------
    def test_the_invoice_button_builds_a_reusable_payment_link(self):
        invoice = self._post_invoice(amount=100.0)
        action = invoice.action_tj_payment_link()
        self.assertEqual(action["res_model"], "vuma.tj.payment.link")
        link = self.env["vuma.tj.payment.link"].browse(action["res_id"])
        self.assertTrue(link.exists())
        self.assertIn(invoice, link.invoice_ids)
        self.assertEqual(link.amount, invoice.amount_residual)
        self.assertTrue(link.pay_url.endswith("/tj/pay/%s" % link.token))

        # Pressing it again hands back the same unused link, not a new URL.
        again = invoice.action_tj_payment_link()
        self.assertEqual(again["res_id"], link.id)

    def test_the_invoice_button_refuses_a_paid_invoice(self):
        from odoo.exceptions import UserError
        invoice = self._post_invoice(amount=100.0)
        invoice = invoice.browse(invoice.id)
        # Settle it through the gateway so the button sees a paid invoice.
        payment = self._new_payment(invoice, amount=100.0)
        patcher, _calls = self._patch_session()
        with patcher:
            payment.action_start_payment()
            payment._apply_gateway_response({
                'transactionStatus': 'PAYMENT_SETTLED',
                'amount': 100.0,
                'transactionId': '123456789',
            })
        invoice.invalidate_recordset()
        self.assertEqual(invoice.amount_residual, 0.0)
        with self.assertRaises(UserError):
            invoice.action_tj_payment_link()
