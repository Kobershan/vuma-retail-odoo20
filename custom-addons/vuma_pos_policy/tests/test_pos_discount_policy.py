# -*- coding: utf-8 -*-
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install')
class TestPosDiscountPolicy(TestPoSCommon):
    """The till says no to manual discounts, but keeps configured specials."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config
        cls.product = cls.create_product(
            'Policy Product', cls.categ_basic, 100.0)

    def setUp(self):
        super().setUp()
        self.open_new_session()

    def _sync_one(self, product, qty=1.0, discount=None):
        line = (product, qty) if discount is None else (product, qty, discount)
        data = self.create_ui_order_data([line])
        result = self.env['pos.order'].sync_from_ui([data])
        return self.env['pos.order'].browse(
            [order['id'] for order in result['pos.order']])

    def test_config_is_forced_to_policy(self):
        self.assertFalse(self.config.manual_discount)
        self.assertFalse(self.config.module_pos_discount)
        self.assertTrue(self.config.restrict_price_control)

        config = self.env['pos.config'].create({'name': 'Policy Test'})
        self.assertFalse(config.manual_discount)
        self.assertFalse(config.module_pos_discount)
        self.assertTrue(config.restrict_price_control)

        for vals in (
            {'manual_discount': True},
            {'module_pos_discount': True},
            {'restrict_price_control': False},
        ):
            with self.assertRaises(UserError):
                config.write(vals)

    def test_manual_line_discount_is_refused(self):
        with self.assertRaises(ValidationError):
            self._sync_one(self.product, discount=10.0)

    def test_zero_discount_is_allowed(self):
        order = self._sync_one(self.product)
        self.assertEqual(order.lines.discount, 0.0)
        self.assertAlmostEqual(order.lines.price_unit, 100.0, places=2)

    def test_configured_pricelist_special_is_allowed(self):
        self.env['product.pricelist.item'].create({
            'pricelist_id': self.pricelist.id,
            'applied_on': '3_global',
            'compute_price': 'discount',
            'price_discount': 10.0,
        })
        order = self._sync_one(self.product)
        self.assertAlmostEqual(order.lines.price_unit, 90.0, places=2)
        self.assertEqual(order.lines.discount, 0.0)

    def test_refund_of_agreed_line_is_allowed(self):
        original = self._sync_one(self.product)
        refund = self.env['pos.order'].create({
            'session_id': self.pos_session.id,
            'partner_id': self.customer.id,
            'amount_tax': 0.0,
            'amount_total': -100.0,
            'amount_paid': -100.0,
            'amount_return': 0.0,
        })
        line = self.env['pos.order.line'].create({
            'order_id': refund.id,
            'product_id': self.product.id,
            'qty': -1.0,
            'price_unit': 100.0,
            'price_subtotal': 100.0,
            'price_subtotal_incl': 100.0,
            'discount': 10.0,
            'refunded_orderline_id': original.lines.id,
        })
        self.assertEqual(line.discount, 10.0)

    def test_back_office_caps_do_not_carry_over(self):
        """The account caps never run; a POS price cut without a discount is
        accepted.  This is the explicit business rule for the till."""
        if 'vuma_max_discount_percent' in self.product.product_tmpl_id._fields:
            self.product.product_tmpl_id.vuma_max_discount_percent = 5.0
        if 'vuma_max_discount_percent' in self.customer._fields:
            self.customer.vuma_max_discount_percent = 5.0

        order = self._sync_one(self.product)
        line = self.env['pos.order.line'].create({
            'order_id': order.id,
            'product_id': self.product.id,
            'qty': 1.0,
            'price_unit': 50.0,
            'price_subtotal': 50.0,
            'price_subtotal_incl': 50.0,
            'discount': 0.0,
        })
        self.assertEqual(line.price_unit, 50.0)
        self.assertEqual(line.discount, 0.0)
