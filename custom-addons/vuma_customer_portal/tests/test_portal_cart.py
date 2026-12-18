# -*- coding: utf-8 -*-
"""Tests for the customer portal shopping cart.

The cart is the part of the portal with real rules: it holds lines owned by
different companies and turns them into one sales order per company when the
customer checks out. These tests drive the ORM the way the controller does.
"""
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_customer_portal'


@tagged('post_install', '-at_install', MODULE)
class TestPortalCart(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sale_journal = cls.env['account.journal'].search([
            ('type', '=', 'sale'),
        ], order='id', limit=1)
        if not cls.sale_journal:
            raise AssertionError('this database needs at least one sales journal')
        cls.company = cls.sale_journal.company_id
        cls.partner = cls.env['res.partner'].create({
            'name': 'Portal Test Customer',
            'customer_rank': 1,
            'company_id': False,
        })
        cls.service = cls.env['product.product'].create({
            'name': 'Portal Test Service',
            'type': 'service',
            'sale_ok': True,
            'list_price': 50.0,
            'taxes_id': [Command.clear()],
        })
        cls.other_service = cls.env['product.product'].create({
            'name': 'Portal Test Service 2',
            'type': 'service',
            'sale_ok': True,
            'list_price': 25.0,
            'taxes_id': [Command.clear()],
        })

    def _new_cart(self, lines=(), partner=None):
        cart = self.env['vuma.portal.cart'].create({
            'partner_id': (partner or self.partner).id,
            'state': 'active',
        })
        for product, quantity, company in lines:
            self.env['vuma.portal.cart.line'].create({
                'cart_id': cart.id,
                'product_id': product.id,
                'quantity': quantity,
                'company_id': company.id,
            })
        return cart

    # ------------------------------------------------------------------
    # Cart basics
    # ------------------------------------------------------------------
    def test_cart_line_subtotal_follows_quantity(self):
        cart = self._new_cart([(self.service, 3.0, self.company)])
        self.assertEqual(cart.line_ids.price_unit, 50.0)
        self.assertEqual(cart.line_ids.amount_subtotal, 150.0)

    def test_checkout_refuses_an_empty_cart(self):
        cart = self._new_cart()
        with self.assertRaises(UserError):
            cart.action_checkout()
        self.assertEqual(cart.state, 'active')

    def test_checkout_refuses_a_basket_over_the_credit_limit(self):
        limited = self.env['res.partner'].create({
            'name': 'Portal Limited Customer',
            'customer_rank': 1,
            'company_id': False,
            'credit_limit': 100.0,
        })
        # 3 x 50 = 150 > the 100.00 limit with an empty exposure.
        cart = self._new_cart([(self.service, 3.0, self.company)], partner=limited)
        with self.assertRaises(UserError) as caught:
            cart.action_checkout()
        self.assertIn('credit limit', str(caught.exception).lower())
        self.assertEqual(cart.state, 'active', 'a refused basket must stay open')

    def test_checkout_stays_within_the_credit_limit(self):
        limited = self.env['res.partner'].create({
            'name': 'Portal Within Limit Customer',
            'customer_rank': 1,
            'company_id': False,
            'credit_limit': 100.0,
        })
        cart = self._new_cart([(self.service, 2.0, self.company)], partner=limited)
        orders = cart.action_checkout()
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders.amount_total, 100.0)

    # ------------------------------------------------------------------
    # Checkout
    # ------------------------------------------------------------------
    def test_checkout_confirms_an_order_and_completes_the_cart(self):
        cart = self._new_cart([
            (self.service, 2.0, self.company),
            (self.other_service, 1.0, self.company),
        ])
        orders = cart.action_checkout()

        self.assertEqual(len(orders), 1)
        self.assertEqual(orders.state, 'sale')
        self.assertEqual(orders.partner_id, self.partner.commercial_partner_id)
        self.assertEqual(len(orders.order_line), 2)
        self.assertEqual(orders.amount_untaxed, 125.0)

        self.assertEqual(cart.state, 'completed')
        self.assertFalse(cart.line_ids, 'a completed cart must not keep its lines')

    def test_checkout_creates_one_order_per_company(self):
        journals = self.env['account.journal'].search([
            ('type', '=', 'sale'),
        ], order='id')
        companies = journals.mapped('company_id')
        if len(companies) < 2:
            self.skipTest('this database has only one company with a sales journal')
        company1, company2 = companies[0], companies[1]

        cart = self._new_cart([
            (self.service, 1.0, company1),
            (self.other_service, 4.0, company2),
        ])
        orders = cart.action_checkout()

        self.assertEqual(len(orders), 2, 'one sales order per source company')
        self.assertEqual(
            set(orders.mapped('company_id')), {company1, company2},
        )
        for order in orders:
            self.assertEqual(order.state, 'sale')
            self.assertEqual(len(order.order_line), 1)
        self.assertEqual(cart.state, 'completed')
