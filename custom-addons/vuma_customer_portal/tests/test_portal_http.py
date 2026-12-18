# -*- coding: utf-8 -*-
"""HTTP smoke test: the portal pages must actually render for a customer.

These routes are plain QWeb pages, so a render mistake (a wrong field name or
a bad t-foreach) only shows up here, not in the ORM tests. The payment-link
route is exercised end to end with a stubbed gateway answer.
"""
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import HttpCase, tagged

MODULE = 'vuma_customer_portal'

SESSION_RESPONSE = {
    'ipgwSId': 'session-http',
    'transactionId': '987654321',
    'redirectUrl': 'https://uat-pg.transactionjunction.com/pay/session-http',
}


@tagged('post_install', '-at_install', MODULE)
class TestPortalHttp(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env['res.users'].create({
            'name': 'Portal Page User',
            'login': 'vuma_portal_page_user',
            'password': 'vuma_portal_page_user',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Portal HTTP Product',
            'type': 'service',
            'sale_ok': True,
            'list_price': 10.0,
            'taxes_id': [Command.clear()],
        })

        # Fixtures for the payment-link route.
        cls.sale_journal = cls.env['account.journal'].search(
            [('type', '=', 'sale')], order='id', limit=1,
        )
        if not cls.sale_journal:
            raise AssertionError('this database needs at least one sales journal')
        cls.company = cls.sale_journal.company_id
        cls.partner = cls.env['res.partner'].create({
            'name': 'TJ HTTP Customer',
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
        cls.provider = cls.env.ref('vuma_tj_payment.payment_provider_tj')
        cls.provider.write({
            'tj_client_id': 'test-client',
            'tj_client_secret': 'test-secret',
            'tj_merchant_id': 'test-merchant',
            'tj_access_token': 'test-token',
            'tj_token_expires_at': fields.Datetime.now() + timedelta(hours=1),
        })

    def _post_invoice(self, amount=100.0):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': fields.Date.context_today(self.env.user),
            'invoice_line_ids': [Command.create({
                'name': 'Portal HTTP line',
                'quantity': 1.0,
                'price_unit': amount,
                'account_id': self.income_account.id,
                'tax_ids': [Command.clear()],
            })],
        })
        invoice.action_post()
        return invoice

    def test_portal_pages_render_for_a_logged_in_customer(self):
        self.authenticate(self.user.login, self.user.password)
        for url in ('/my/shop', '/my/orders', '/my/invoices'):
            response = self.url_open(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotIn(b'Traceback', response.content, url)

        response = self.url_open('/my/shop/product/%s' % self.product.id)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'Traceback', response.content)

        # An empty cart has nowhere to go but back to the shop.
        response = self.url_open('/my/cart', allow_redirects=False)
        self.assertIn(response.status_code, (200, 302, 303), '/my/cart')

    def test_an_unknown_payment_link_redirects_instead_of_crashing(self):
        # The link route is public, but Odoo still needs a session cookie to
        # know which database an anonymous visitor is talking to.
        self.authenticate(None, None)
        response = self.url_open('/tj/pay/not-a-real-token', allow_redirects=False)
        self.assertIn(
            response.status_code, (302, 303), repr(response.content[:600]),
        )
        self.assertIn('/my/invoices', response.headers.get('Location', ''))

    def test_a_payment_link_sends_the_customer_to_the_gateway(self):
        link = self.env['vuma.tj.payment.link'].action_generate(self._post_invoice())
        self.authenticate(None, None)

        with patch.object(
            type(self.provider), '_send_api_request',
            return_value=dict(SESSION_RESPONSE),
        ):
            response = self.url_open('/tj/pay/%s' % link.token, allow_redirects=False)

        self.assertIn(response.status_code, (302, 303), repr(response.content[:600]))
        self.assertEqual(response.headers.get('Location'), SESSION_RESPONSE['redirectUrl'])
        self.assertEqual(link.state, 'pending')
        self.assertTrue(link.payment_id, 'the link must have started a payment')
        self.assertTrue(link.payment_id.merchant_ref.startswith('VJ'))

    def test_the_webhook_verifies_and_applies_the_gateway_status(self):
        link = self.env['vuma.tj.payment.link'].action_generate(self._post_invoice())
        with patch.object(
            type(self.provider), '_send_api_request',
            return_value=dict(SESSION_RESPONSE),
        ):
            link.action_create_payment()
        payment = link.payment_id
        self.assertEqual(payment.state, 'pending')

        self.authenticate(None, None)
        with patch.object(
            type(self.provider), '_send_api_request',
            return_value={
                'transactionStatus': 'PAYMENT_SETTLED',
                'amount': link.amount,
                'transactionId': SESSION_RESPONSE['transactionId'],
            },
        ):
            response = self.url_open('/payment/tj/webhook', json={
                'merchantRef': payment.merchant_ref,
                'transactionId': SESSION_RESPONSE['transactionId'],
            })

        self.assertEqual(response.status_code, 200, response.content[:600])
        self.assertEqual(response.json().get('status'), 'done', response.content)
        # The webhook ran in its own cursor: drop what the cache still holds.
        self.env.invalidate_all()
        self.assertEqual(payment.state, 'done')
        self.assertEqual(link.state, 'done', 'a settled charge pays its link')

    def test_the_return_url_sends_the_customer_back_to_their_invoices(self):
        self.authenticate(None, None)
        response = self.url_open(
            '/payment/tj/return?merchant_ref=NOSUCHREF&result=success',
            allow_redirects=False,
        )
        self.assertIn(response.status_code, (302, 303), repr(response.content[:600]))
        self.assertIn('/my/invoices', response.headers.get('Location', ''))
