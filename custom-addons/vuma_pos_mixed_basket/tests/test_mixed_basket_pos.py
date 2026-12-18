# -*- coding: utf-8 -*-
"""One till, one payment, two companies -- driven through ``sync_from_ui``.

These tests exercise the exact call the browser makes at checkout and check
everything the mixed basket promises:

* the basket is split into one ``pos.order`` per trading company, and both
  halves come back in the sync response so the browser holds both;
* every cent of the tender is split so each half is paid exactly, with the
  change staying on the till company's order;
* each half is invoiced once, on its own company's own sale journal, and
  the foreign invoice is settled from the foreign company's own cash;
* both till slips come back from a single call;
* a plain single-company basket, and a wholly foreign one, behave as they
  should;
* product/tax loading and the closing screen see both companies.
"""
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install')
class TestVumaMixedBasketPos(TestPoSCommon):
    """The mixed basket flow on a till flagged as a Mixed Basket Till."""

    # The basket used by most tests:
    #   1 x 100.00 + 7% tax on the till's own goods ...... 107.00  -> till
    #   1 x  50.00 shared good (only the other company
    #        holds stock of it) ...........................  50.00  -> other
    #   2 x  50.00 of the other company's goods .......... 100.00  -> other
    #   total ............................................ 257.00
    # Tendered with 300.00 cash, so 43.00 comes back as change.
    MIXED_TOTAL = 257.0
    TENDERED = 300.0
    CHANGE = 43.0
    TILL_HALF = 107.0
    OTHER_HALF = 150.0

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # The scope helpers find the trading companies by name, so ours have
        # to be the only ones wearing those names. Development databases
        # already contain a Trade Rite / Siyaya DC pair: park it for the
        # duration of the transaction (everything is rolled back afterwards).
        Company = cls.env['res.company'].sudo()
        for company in Company.search([('name', 'in', ['Trade Rite', 'Siyaya DC'])]):
            company.name = '%s (parked)' % company.name

        # The till runs from this company; the other one carries the goods
        # the till does not own. Both come with a full set of books from the
        # accounting test harness.
        cls.company.name = 'Trade Rite'
        cls.other_company_data = cls.setup_other_company(name='Siyaya DC')
        cls.other_company = cls.other_company_data['company']

        # A warehouse to deliver from: the till's own company got one
        # implicitly when its pos.config was created, and setting up the
        # other company's books brings one along with it -- only create one
        # if that somehow did not happen. sudo: creating a warehouse runs
        # ``res.config.settings`` under the hood (multi-warehouse group),
        # which writes on every company's picking types.
        Warehouse = cls.env['stock.warehouse'].sudo()
        cls.other_warehouse = Warehouse.search(
            [('company_id', '=', cls.other_company.id)], order='sequence, id', limit=1)
        if not cls.other_warehouse:
            cls.other_warehouse = Warehouse.create({
                'name': '%s Warehouse' % cls.other_company.name,
                'code': 'MIX%s' % cls.other_company.id,
                'company_id': cls.other_company.id,
                'partner_id': cls.other_company.partner_id.id,
            })

        # The cashier is allowed to work in both companies -- that is the
        # whole premise of the mixed basket till.
        cls.env.user.company_ids = [Command.set((cls.company | cls.other_company).ids)]
        cls.env.user.company_id = cls.company.id

        # Income accounts for the category in both companies, so each half
        # invoices onto its own books without depending on demo data (sudo:
        # category writes need the product manager group, this is pure test
        # scaffolding).
        cls.categ_basic.sudo().with_company(cls.company).write({
            'property_account_income_categ_id': cls.company_data['default_account_revenue'].id,
        })
        cls.categ_basic.sudo().with_company(cls.other_company).write({
            'property_account_income_categ_id': cls.other_company_data['default_account_revenue'].id,
        })

        # Turn the till into a mixed basket till. This also creates the
        # walk-in customer and the other company's (config-less) tenders.
        cls.basic_config.vuma_mixed_basket = True

        # Goods: ours, theirs, and a shared one only the other company has
        # in stock -- the source rule must send it across.
        cls.domestic_product = cls.create_product(
            'Mixed Basket Domestic', cls.categ_basic, 100.0,
            tax_ids=[cls.taxes['tax7'].id],
            sale_account=cls.company_data['default_account_revenue'],
        )
        cls.shared_product = cls.env['product.product'].create({
            'name': 'Mixed Basket Shared',
            'is_storable': True,
            'available_in_pos': True,
            'categ_id': cls.categ_basic.id,
            'lst_price': 50.0,
            'taxes_id': [(5, 0, 0)],
            'company_id': False,
        })
        cls.foreign_product = cls.env['product.product'].with_company(cls.other_company).create({
            'name': 'Mixed Basket Foreign',
            'is_storable': True,
            'available_in_pos': True,
            'categ_id': cls.categ_basic.id,
            'lst_price': 50.0,
            'taxes_id': [(5, 0, 0)],
            'company_id': cls.other_company.id,
        })
        # Unwrap the ``with_company`` context: the recordset would carry
        # ``allowed_company_ids=[Siyaya, Trade]``, which a test that narrows
        # the cashier to one company (see ``test_basket_is_refused...``) would
        # then trip over as an AccessError long before reaching the till.
        cls.foreign_product = cls.env['product.product'].browse(cls.foreign_product.id)

        # Stock: our goods in our warehouse, their goods and the shared one
        # in theirs -- which is what decides where the shared good is drawn
        # from.
        till_warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.env['stock.quant'].create({
            'product_id': cls.domestic_product.id,
            'location_id': till_warehouse.lot_stock_id.id,
            'quantity': 100.0,
            'company_id': cls.company.id,
        })
        for product in (cls.foreign_product, cls.shared_product):
            cls.env['stock.quant'].create({
                'product_id': product.id,
                'location_id': cls.other_warehouse.lot_stock_id.id,
                'quantity': 100.0,
                'company_id': cls.other_company.id,
            })

        # A tax of the other company, to prove tax loading reaches it too.
        cls.other_tax = cls.env['account.tax'].create({
            'name': 'Siyaya Sales VAT',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'company_id': cls.other_company.id,
        })

    def setUp(self):
        super().setUp()
        self.config = self.basic_config
        self.open_new_session()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _mixed_params(self, uuid=None, payments=None, amount_return=-CHANGE):
        """Order payload for the standard three-line mixed basket."""
        return {
            'pos_order_lines_ui_args': [
                (self.domestic_product, 1),
                (self.shared_product, 1),
                (self.foreign_product, 2),
            ],
            'customer': self.customer,
            'payments': payments if payments is not None else [(self.cash_pm1, self.TENDERED)],
            'uuid': uuid or self.create_random_uid(),
            'pos_order_ui_args': {
                'config_id': self.config.id,
                'amount_return': amount_return,
            },
        }

    def _create_mixed_basket(self, **kwargs):
        """Run the standard basket through ``sync_from_ui``.

        Returns the till company's order (the one the browser owns) and the
        sibling carrying the other company's goods. The sibling coming back
        in the sync response at all is part of what is being tested.
        """
        params = self._mixed_params(**kwargs)
        orders = self._create_orders([params])
        self.assertEqual(
            len(orders), 2,
            "both halves of the basket must come back from the sync",
        )
        primary = orders[params['uuid']]
        sibling = next(order for order in orders.values() if order.id != primary.id)
        return primary, sibling

    # ------------------------------------------------------------------
    # The split
    # ------------------------------------------------------------------
    def test_mixed_basket_is_split_into_one_order_per_company(self):
        primary, sibling = self._create_mixed_basket()

        # One order per company, inside the same session.
        session_orders = self.pos_session.get_session_orders()
        self.assertEqual(session_orders, primary | sibling)
        self.assertEqual(primary.company_id, self.company)
        self.assertEqual(sibling.company_id, self.other_company)

        # The lines went where their stock is: our goods (and nothing else)
        # stayed on the till's order, the other company's goods -- including
        # the shared one only it holds -- moved across.
        self.assertEqual(primary.lines.product_id, self.domestic_product)
        self.assertEqual(
            sibling.lines.product_id,
            self.shared_product | self.foreign_product)
        self.assertTrue(all(
            line.vuma_source_company_id == self.company for line in primary.lines))
        self.assertTrue(all(
            line.vuma_source_company_id == self.other_company for line in sibling.lines))

        # Both orders are flagged as one basket.
        self.assertTrue(primary.vuma_mixed_split)
        self.assertTrue(sibling.vuma_mixed_split)
        self.assertEqual(primary.vuma_split_group, primary.uuid)
        self.assertEqual(sibling.vuma_split_group, primary.uuid)

        # The money: 300.00 tendered, 150.00 follows the other company's
        # goods, the till keeps 150.00 and hands back 43.00 change -- so
        # both halves are paid to the cent.
        self.assertAlmostEqual(primary.amount_total, self.TILL_HALF, places=2)
        self.assertAlmostEqual(sibling.amount_total, self.OTHER_HALF, places=2)

        till_cash = primary.payment_ids.filtered(
            lambda payment: not payment.is_change)
        change = primary.payment_ids.filtered('is_change')
        self.assertEqual(len(till_cash), 1)
        self.assertEqual(till_cash.payment_method_id, self.cash_pm1)
        self.assertAlmostEqual(till_cash.amount, 150.0, places=2)
        self.assertEqual(len(change), 1)
        self.assertAlmostEqual(change.amount, -self.CHANGE, places=2)

        self.assertEqual(len(sibling.payment_ids), 1)
        foreign_tender = sibling.payment_ids
        self.assertEqual(foreign_tender.payment_method_id.company_id, self.other_company)
        self.assertEqual(foreign_tender.payment_method_id.type, 'cash')
        self.assertAlmostEqual(foreign_tender.amount, self.OTHER_HALF, places=2)

        for order in (primary, sibling):
            self.assertEqual(order.state, 'paid')
            self.assertAlmostEqual(
                order.amount_paid, order.amount_total, places=2,
                msg='%s must be paid exactly' % order.company_id.display_name,
            )

        # Both halves are invoiced, each on its own company's sale journal.
        for order, company, amount, journal in (
            (primary, self.company, self.TILL_HALF, self.company_data['default_journal_sale']),
            (sibling, self.other_company, self.OTHER_HALF,
             self.other_company_data['default_journal_sale']),
        ):
            invoice = order.account_move
            self.assertTrue(invoice, '%s must be invoiced' % order.display_name)
            self.assertTrue(order.is_singly_invoiced)
            self.assertEqual(invoice.state, 'posted')
            self.assertEqual(invoice.company_id, company)
            self.assertEqual(invoice.journal_id, journal)
            self.assertAlmostEqual(invoice.amount_total, amount, places=2)
            term_lines = invoice.line_ids.filtered(
                lambda line: line.display_type == 'payment_term')
            self.assertTrue(term_lines)
            self.assertTrue(all(line.reconciled for line in term_lines))

        # The foreign invoice was settled with the foreign company's own
        # cash, from its own journal -- the session statement never sees it.
        foreign_payments = self.env['account.payment'].sudo().search([
            ('company_id', '=', self.other_company.id),
            ('journal_id', '=',
             self.other_company_data['default_journal_cash'].id),
        ])
        self.assertTrue(foreign_payments)
        self.assertAlmostEqual(
            sum(foreign_payments.mapped('amount')), self.OTHER_HALF, places=2)
        # Odoo 20 dropped 'posted' from account.payment: a settled payment
        # reads 'reconciled' (or 'paid' while part of it is still open).
        self.assertTrue(
            all(payment.state in ('paid', 'reconciled')
                for payment in foreign_payments),
            'settlement payments must be posted, got: %s' % [
                (payment.name, payment.state, payment.amount)
                for payment in foreign_payments])

        # Each half is delivered from its own company's warehouse.
        self.assertTrue(primary.picking_ids)
        self.assertTrue(sibling.picking_ids)
        self.assertTrue(all(
            picking.picking_type_id.company_id == self.company
            for picking in primary.picking_ids))
        self.assertTrue(all(
            picking.picking_type_id.company_id == self.other_company
            for picking in sibling.picking_ids))

    # ------------------------------------------------------------------
    # Till slips
    # ------------------------------------------------------------------
    def test_two_till_slips_are_printed_from_one_checkout(self):
        primary, sibling = self._create_mixed_basket()

        slips = self.env['pos.order'].get_vuma_till_slips(primary.id)
        self.assertEqual(len(slips), 2)

        # Reprinting from the other half hands back the same two slips, in
        # the same order: the till's company first.
        from_sibling = self.env['pos.order'].get_vuma_till_slips(sibling.id)
        self.assertEqual(
            [slip['extra_data']['vuma_slip_number'] for slip in slips], [1, 2])
        self.assertEqual(
            [slip['extra_data']['vuma_slip_number'] for slip in from_sibling], [1, 2])

        for slip in slips:
            extra = slip['extra_data']
            self.assertEqual(extra['vuma_slip_count'], 2)
            self.assertTrue(extra['vuma_combined_total'])
            self.assertTrue(extra['vuma_company_address'])

        # Each slip points at the other one and carries its own company's
        # goods only.
        self.assertEqual(
            slips[0]['extra_data']['vuma_other_slip_reference'],
            sibling.pos_reference)
        self.assertEqual(
            slips[1]['extra_data']['vuma_other_slip_reference'],
            primary.pos_reference)
        self.assertEqual(slips[0]['company']['id'], self.company.id)
        self.assertEqual(slips[1]['company']['id'], self.other_company.id)
        slip0_products = {line['product_id'] for line in slips[0]['lines']}
        slip1_products = {line['product_id'] for line in slips[1]['lines']}
        self.assertIn(self.domestic_product.id, slip0_products)
        self.assertNotIn(self.foreign_product.id, slip0_products)
        self.assertNotIn(self.shared_product.id, slip0_products)
        # The other company's slip carries the goods it stocks: its own
        # product and the shared one only it holds.
        self.assertEqual(
            slip1_products,
            {self.shared_product.id, self.foreign_product.id})

    # ------------------------------------------------------------------
    # Baskets that must NOT split
    # ------------------------------------------------------------------
    def test_single_company_basket_is_left_alone(self):
        params = {
            'pos_order_lines_ui_args': [(self.domestic_product, 1)],
            'customer': self.customer,
            'payments': [(self.cash_pm1, self.TILL_HALF)],
            'uuid': self.create_random_uid(),
            'pos_order_ui_args': {'config_id': self.config.id},
        }
        orders = self._create_orders([params])
        self.assertEqual(len(orders), 1)

        order = orders[params['uuid']]
        self.assertEqual(order.company_id, self.company)
        self.assertFalse(order.vuma_mixed_split)
        self.assertFalse(order.vuma_split_group)
        self.assertFalse(order.to_invoice)
        self.assertFalse(order.account_move)
        self.assertTrue(all(
            line.vuma_source_company_id == self.company for line in order.lines))
        self.assertAlmostEqual(order.amount_paid, order.amount_total, places=2)

        # One slip, and no mixed-basket extras on it.
        slips = self.env['pos.order'].get_vuma_till_slips(order.id)
        self.assertEqual(len(slips), 1)
        self.assertFalse(slips[0]['extra_data'].get('vuma_slip_count'))

    def test_wholly_foreign_basket_changes_hands(self):
        """Nothing of the till's own company: one order, no second slip."""
        params = {
            'pos_order_lines_ui_args': [(self.foreign_product, 2)],
            'customer': self.customer,
            'payments': [(self.cash_pm1, 100.0)],
            'uuid': self.create_random_uid(),
            'pos_order_ui_args': {'config_id': self.config.id},
        }
        orders = self._create_orders([params])
        self.assertEqual(len(orders), 1)

        order = orders[params['uuid']]
        self.assertEqual(order.company_id, self.other_company)
        self.assertFalse(order.vuma_mixed_split)
        self.assertAlmostEqual(order.amount_paid, order.amount_total, places=2)

        # The tenders changed hands with the goods: every cent is now on the
        # other company's own payment method.
        self.assertTrue(order.payment_ids)
        self.assertTrue(all(
            payment.payment_method_id.company_id == self.other_company
            for payment in order.payment_ids))
        self.assertAlmostEqual(
            sum(order.payment_ids.mapped('amount')), 100.0, places=2)

        # Invoiced and delivered in the other company.
        invoice = order.account_move
        self.assertTrue(invoice)
        self.assertEqual(invoice.company_id, self.other_company)
        self.assertEqual(
            invoice.journal_id, self.other_company_data['default_journal_sale'])
        self.assertTrue(order.picking_ids)
        self.assertTrue(all(
            picking.picking_type_id.company_id == self.other_company
            for picking in order.picking_ids))

        # ... and only one slip: the second one would repeat the first.
        slips = self.env['pos.order'].get_vuma_till_slips(order.id)
        self.assertEqual(len(slips), 1)

    # ------------------------------------------------------------------
    # Loading both companies' data
    # ------------------------------------------------------------------
    def test_product_and_tax_loading_reaches_the_other_company(self):
        ProductTemplate = self.env['product.template']
        products = ProductTemplate.search(
            ProductTemplate._load_pos_data_domain({'pos.config': self.config}))
        self.assertIn(self.domestic_product.product_tmpl_id, products)
        self.assertIn(self.foreign_product.product_tmpl_id, products)
        self.assertIn(self.shared_product.product_tmpl_id, products)

        Tax = self.env['account.tax']
        taxes = Tax.search(Tax._load_pos_data_domain({'pos.config': self.config}))
        self.assertIn(self.taxes['tax7'], taxes)
        self.assertIn(self.other_tax, taxes)

        # A till that is not a mixed basket till only loads its own.
        plain_products = ProductTemplate.search(
            ProductTemplate._load_pos_data_domain(
                {'pos.config': self.other_currency_config}))
        self.assertNotIn(self.foreign_product.product_tmpl_id, plain_products)
        plain_taxes = Tax.search(
            Tax._load_pos_data_domain(
                {'pos.config': self.other_currency_config}))
        self.assertNotIn(self.other_tax, plain_taxes)

    # ------------------------------------------------------------------
    # Closing screen
    # ------------------------------------------------------------------
    def test_foreign_cash_is_promised_on_the_closing_screen(self):
        """The drawer holds both companies' money; the statement only one."""
        self._create_mixed_basket()

        data = self.pos_session.get_closing_control_data()
        cash = data['default_cash_details']
        # The till company's 107.00 already sits on the session statement
        # (its invoice settled it); the other company's 150.00 is promised
        # on top, so the drawer still adds up to the 257.00 left in it
        # after the 43.00 change was handed back.
        self.assertAlmostEqual(cash['amount'], self.MIXED_TOTAL, places=2)
        self.assertAlmostEqual(cash['payment_amount'], self.OTHER_HALF, places=2)

    def test_foreign_bank_tender_is_listed_on_the_closing_screen(self):
        """Non-cash tenders of the other company are shown, not booked."""
        self._create_mixed_basket(
            payments=[(self.bank_pm1, self.MIXED_TOTAL)],
            amount_return=0.0,
        )
        foreign_bank = self.env['pos.payment.method']._vuma_twin_method(
            self.bank_pm1, self.other_company)

        data = self.pos_session.get_closing_control_data()
        # No cash changed hands at all.
        self.assertAlmostEqual(
            data['default_cash_details']['amount'], 0.0, places=2)
        self.assertAlmostEqual(
            data['default_cash_details']['payment_amount'], 0.0, places=2)

        entries = {entry['id']: entry for entry in data['non_cash_payment_methods']}
        # The till company's bank tender, and the other company's half from
        # its own bank method (it is not one of this session's methods, so
        # it has to be added).
        self.assertAlmostEqual(
            entries[self.bank_pm1.id]['amount'], self.TILL_HALF, places=2)
        self.assertIn(foreign_bank.id, entries)
        self.assertAlmostEqual(
            entries[foreign_bank.id]['amount'], self.OTHER_HALF, places=2)

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------
    def test_basket_is_refused_without_the_other_company(self):
        """A cashier who may not work in both companies gets a clear error."""
        # The browser builds its payload while the basket is still legal
        # (product data is loaded when the session opens); the server must
        # refuse it with a clear message once the cashier's companies no
        # longer cover the goods in it.
        params = self._mixed_params()
        order_data = [self.create_ui_order_data(**params)]
        self.env.user.company_ids = [Command.set(self.company.ids)]

        with self.assertRaises(UserError) as caught:
            self.env['pos.order'].sync_from_ui(order_data)
        self.assertIn('allowed companies', str(caught.exception))
