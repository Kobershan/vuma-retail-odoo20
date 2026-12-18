# -*- coding: utf-8 -*-
"""Tests for the Transaction Junction till integration.

The Junction@POS service is never contacted: ``_tj_pos_request`` is replaced
by a stub that records the payload and answers with a canned response. These
tests pin down the contract with the terminal:

1. the provider is offered to the point of sale as a terminal provider;
2. the amount is sent in minor units (cents);
3. only ``response_code == "00"`` approves a payment;
4. a terminal that cannot be reached refuses the payment instead of
   breaking the sale;
5. only a PoS user can start a sale, and only on a Transaction Junction
   payment method.
"""
import requests

from odoo import Command
from odoo.exceptions import AccessDenied, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from unittest.mock import patch

MODULE = 'vuma_tj_pos'


class FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, data, status_code=200, invalid_json=False):
        self._data = data
        self.status_code = status_code
        self._invalid_json = invalid_json

    def json(self):
        if self._invalid_json:
            raise ValueError('not json')
        return self._data


@tagged('post_install', '-at_install', MODULE)
class TestTJPos(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env['account.journal'].search(
            [('type', '=', 'bank')], order='id', limit=1,
        )
        if not cls.journal:
            cls.journal = cls.env['account.journal'].search(
                [('type', '=', 'cash')], order='id', limit=1,
            )
        if not cls.journal:
            cls.journal = cls.env['account.journal'].create({
                'name': 'TJ Test Bank',
                'code': 'TJBK',
                'type': 'bank',
                'company_id': cls.env.company.id,
            })
        cls.company = cls.journal.company_id
        cls.method = cls.env['pos.payment.method'].create({
            'name': 'TJ Card',
            'type': 'bank',
            'journal_id': cls.journal.id,
            'company_id': cls.company.id,
            'payment_method_type': 'terminal',
            'payment_provider': 'tj',
            'tj_terminal_url': 'http://till.local:20001/tjpos/v1',
        })
        cls.pos_user = cls.env['res.users'].create({
            'name': 'TJ POS Cashier',
            'login': 'vuma_tj_pos_cashier',
            'password': 'vuma_tj_pos_cashier',
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set([cls.env.ref('point_of_sale.group_pos_user').id])],
        })
        cls.plain_user = cls.env['res.users'].create({
            'name': 'TJ Back Office',
            'login': 'vuma_tj_pos_backoffice',
            'password': 'vuma_tj_pos_backoffice',
            'company_id': cls.company.id,
            'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _call(self, user, amount=12.34, reference='POS-UUID-1', method=None):
        """Run the terminal call as `user`, with a predictable company context."""
        method = method or self.method
        return self.env['pos.payment.method'].with_user(user).with_context(
            allowed_company_ids=self.company.ids,
        ).tj_card_payment(method.id, amount, reference)

    def _stub_terminal(self, data=None, status_code=200, invalid_json=False,
                       error=None):
        """Replace the terminal call; yields the list of recorded requests."""
        calls = []

        def fake_request(method_self, url, payload):
            calls.append({'url': url, 'payload': dict(payload)})
            if error is not None:
                raise error
            return FakeResponse(
                data or {}, status_code=status_code, invalid_json=invalid_json,
            )

        return patch.object(type(self.method), '_tj_pos_request', new=fake_request), calls

    # ------------------------------------------------------------------
    # Provider registration
    # ------------------------------------------------------------------
    def test_provider_is_registered_for_the_pos(self):
        selection = self.env['pos.payment.method']._get_terminal_provider_selection()
        self.assertIn(('tj', 'Transaction Junction'), selection)

        providers = self.env['pos.payment.method'].get_payment_providers()
        entry = [p for p in providers if p['provider'] == 'tj']
        self.assertEqual(len(entry), 1, 'the TJ provider must be offered once')
        self.assertEqual(entry[0]['type'], 'terminal')
        self.assertEqual(entry[0]['module'], 'vuma_tj_pos')

        status = [
            p for p in self.env['pos.payment.method'].get_provider_status()
            if p['provider'] == 'tj'
        ][0]
        self.assertEqual(status['state'], 'installed')

    def test_the_method_is_a_terminal_for_transaction_junction(self):
        self.assertEqual(self.method.payment_provider, 'tj')
        self.assertEqual(self.method.payment_method_type, 'terminal')
        self.assertEqual(
            self.method._tj_pos_endpoint(),
            'http://till.local:20001/tjpos/v1/card',
        )
        # A trailing slash on the configured URL must not double up.
        self.method.tj_terminal_url = 'http://till.local:20001/tjpos/v1/'
        self.assertEqual(
            self.method._tj_pos_endpoint(),
            'http://till.local:20001/tjpos/v1/card',
        )

    # ------------------------------------------------------------------
    # The call itself
    # ------------------------------------------------------------------
    def test_amount_is_sent_in_cents(self):
        patcher, calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            result = self._call(self.pos_user, amount=12.34)

        self.assertEqual(len(calls), 1)
        payload = calls[0]['payload']
        self.assertEqual(payload['amount'], 1234, 'Junction@POS wants cents')
        self.assertEqual(payload['currency'], self.company.currency_id.name)
        self.assertEqual(payload['paymentMethod'], 'card')
        self.assertTrue(payload['merchantRef'].startswith('VJ'))
        self.assertEqual(calls[0]['url'], 'http://till.local:20001/tjpos/v1/card')
        self.assertEqual(result['amount_cents'], 1234)

    def test_response_code_00_approves_the_payment(self):
        patcher, calls = self._stub_terminal({
            'response_code': '00',
            'transaction_id': 'TX-9',
            'approval_code': 'AP-7',
            'message': 'Approved',
        })
        with patcher:
            result = self._call(self.pos_user, amount=45.5)

        self.assertTrue(result['approved'])
        self.assertEqual(result['response_code'], '00')
        self.assertEqual(result['transaction_ref'], 'TX-9')
        self.assertEqual(result['approval_code'], 'AP-7')
        self.assertEqual(result['amount_cents'], 4550)

        self.method.sudo().invalidate_recordset()
        self.assertIn(
            'TX-9', self.method.sudo().tj_latest_response or '',
            'the terminal answer must be kept for audit',
        )

    def test_any_other_response_code_refuses_the_payment(self):
        patcher, calls = self._stub_terminal({
            'response_code': '05',
            'message': 'Insufficient funds',
        })
        with patcher:
            result = self._call(self.pos_user)

        self.assertFalse(result['approved'])
        self.assertEqual(result['response_code'], '05')
        self.assertEqual(result['message'], 'Insufficient funds')

    def test_a_non_json_answer_is_a_refusal(self):
        patcher, calls = self._stub_terminal(status_code=502, invalid_json=True)
        with patcher:
            result = self._call(self.pos_user)

        self.assertFalse(result['approved'])
        self.assertIn('502', result['message'])

    def test_an_unreachable_terminal_refuses_the_payment(self):
        patcher, calls = self._stub_terminal(
            error=requests.exceptions.ConnectionError('connection refused'),
        )
        with patcher:
            result = self._call(self.pos_user)

        self.assertFalse(result['approved'])
        self.assertIn('terminal', result['message'].lower())
        self.assertEqual(calls[0]['payload']['amount'], 1234)

    def test_merchant_ref_stays_within_25_characters(self):
        patcher, calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            result = self._call(self.pos_user, reference='a/very long reference 1234567890')

        ref = result['merchant_ref']
        self.assertLessEqual(len(ref), 25)
        self.assertTrue(ref.startswith('VJ'))
        self.assertNotIn('/', ref)

        patcher, empty_calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            empty = self._call(self.pos_user, reference='')
        self.assertTrue(empty['merchant_ref'].startswith('VJ'))
        self.assertLessEqual(len(empty['merchant_ref']), 25)
        self.assertEqual(len(empty_calls), 1)

    # ------------------------------------------------------------------
    # Who may call it
    # ------------------------------------------------------------------
    def test_only_a_pos_user_can_start_a_sale(self):
        patcher, calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            with self.assertRaises(AccessDenied):
                self._call(self.plain_user)
        self.assertFalse(calls, 'nothing must be sent to the terminal')

    def test_a_non_tj_method_cannot_use_the_endpoint(self):
        other = self.env['pos.payment.method'].create({
            'name': 'Store Credit',
            'type': 'pay_later',
            'company_id': self.company.id,
            'payment_method_type': 'none',
        })
        patcher, calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            with self.assertRaises(UserError):
                self._call(self.pos_user, method=other)
        self.assertFalse(calls)

    def test_a_zero_amount_is_refused(self):
        patcher, calls = self._stub_terminal({'response_code': '00'})
        with patcher:
            with self.assertRaises(UserError):
                self._call(self.pos_user, amount=0)
        self.assertFalse(calls)
