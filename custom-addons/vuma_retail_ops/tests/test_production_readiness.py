# -*- coding: utf-8 -*-
"""Production-readiness checks: money and access.

These are the tests a go-live review runs before signing off:

* the cost chain (Gross Cost + landed costs -> Nett Cost -> base price ->
  price-list rows -> Sales Price) is internally consistent and survives the
  edge cases (zero cost, zero VAT, every solver driver, a changed pack size);
* a product's Sales Price reaches the quotation, the tax and the posted
  invoice with the right totals, with and without a line discount, and with
  VAT inside or outside the price;
* the maximum-discount control cannot be walked around by editing the unit
  price instead of the discount %, nor by changing the customer after the
  line was written;
* the new price-list tables and the discount / list settings on a customer
  are not reachable by portal, public or unprivileged users, and editing
  them needs the same ``action.price_edit`` permission as a selling price;
* SQL-ish input in a search does not escape into the database.
"""
from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

from odoo.addons.vuma_retail_ops.models.product_pricing import PRICING_FIELDS

PRICE = 'action.price_edit'


@tagged('post_install', '-at_install')
class VumaProductionFinanceTest(TransactionCase):
    """The money: cost -> price -> order -> tax -> invoice."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.account_price_include = 'tax_excluded'
        cls.unit = cls.env.ref('uom.product_uom_unit')
        cls.vat = cls.env['account.tax'].create({
            'name': 'PR VAT 15',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'company_id': cls.company.id,
            'price_include_override': 'tax_excluded',
        })
        cls.vat_incl = cls.env['account.tax'].create({
            'name': 'PR VAT 15 Incl',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'company_id': cls.company.id,
            'price_include_override': 'tax_included',
        })
        cls.zero = cls.env['account.tax'].create({
            'name': 'PR Zero Rated',
            'amount': 0.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'company_id': cls.company.id,
            'price_include_override': 'tax_excluded',
        })
        cls.product = cls.env['product.template'].create({
            'name': 'PR Priced Item',
            'type': 'consu',
            'invoice_policy': 'order',
            'taxes_id': [Command.set(cls.vat.ids)],
            'vuma_gross_cost': 100.0,
        })

    # ---------------------------------------------------------------- helpers

    def _new_product(self, **vals):
        values = {
            'name': 'PR Item',
            'type': 'consu',
            'invoice_policy': 'order',
            'taxes_id': [Command.set(self.vat.ids)],
            'vuma_gross_cost': 100.0,
        }
        values.update(vals)
        return self.env['product.template'].create(values)

    def _row(self, template=None, **vals):
        values = {
            'template_id': (template or self.product).id,
            'price_list_id': self.env.ref(
                'vuma_retail_ops.price_list_account').id,
            'min_qty': 1.0,
        }
        values.update(vals)
        return self.env['vuma.product.price.line'].create(values)

    def _order(self, partner=None, product=None, qty=1.0, discount=0.0,
               price_unit=None, pricelist=None):
        partner = partner or self.env['res.partner'].create({
            'name': 'PR Buyer',
        })
        product = product or self.product.product_variant_id
        line = {
            'product_id': product.id,
            'product_uom_qty': qty,
            'discount': discount,
        }
        if price_unit is not None:
            line['price_unit'] = price_unit
        vals = {
            'partner_id': partner.id,
            'order_line': [Command.create(line)],
        }
        if pricelist is not None:
            vals['pricelist_id'] = pricelist.id
        # Mixed-basket users (the admin is one) default every new quote to a
        # cross-company basket that splits on confirm.  These tests are about a
        # normal single-company sale, so pin the flag when the module is there.
        if 'vuma_is_mixed_basket' in self.env['sale.order']._fields:
            vals['vuma_is_mixed_basket'] = False
        return self.env['sale.order'].create(vals)

    # ------------------------------------------------------------ cost chain

    def test_landed_costs_add_up_to_the_nett_cost_and_cost_price(self):
        self.product.write({
            'vuma_gross_cost': 200.0,
            'vuma_transport_cost': 20.0,
            'vuma_import_duty_percent': 10.0,
        })
        # 200 gross + 20 transport + 20 duty (10% of gross).
        self.assertAlmostEqual(self.product.vuma_nett_cost, 240.0)
        self.assertAlmostEqual(self.product.standard_price, 240.0)

    def test_a_disabled_landed_cost_does_not_reach_the_nett_cost(self):
        self.product.write({
            'vuma_gross_cost': 100.0,
            'vuma_transport_cost': 10.0,
        })
        self.assertAlmostEqual(self.product.vuma_nett_cost, 110.0)
        self.company.vuma_cost_include_transport = False
        try:
            self.product.invalidate_recordset()
            self.assertAlmostEqual(self.product.vuma_nett_cost, 100.0)
        finally:
            self.company.vuma_cost_include_transport = True

    def test_every_pricing_driver_is_a_fixed_point(self):
        """Typing the same number twice must not move the other three."""
        cases = {
            'vuma_markup_percent': 30.0,
            'vuma_markup_value': 30.0,
            'vuma_selling_ex_vat': 130.0,
            'vuma_selling_inc_vat': 149.5,
        }
        for driver, value in cases.items():
            with self.subTest(driver=driver):
                self.product.write({
                    'vuma_pricing_driver': driver,
                    driver: value,
                })
                before = {name: self.product[name] for name in PRICING_FIELDS}
                self.product.write({driver: value})
                self.product.invalidate_recordset()
                after = {name: self.product[name] for name in PRICING_FIELDS}
                for name in PRICING_FIELDS:
                    self.assertAlmostEqual(
                        after[name], before[name], places=6,
                        msg='%s drifted when re-typing %s' % (name, driver))

    def test_vat_inclusive_and_exclusive_agree(self):
        self.product.write({'vuma_markup_percent': 30.0})
        self.assertAlmostEqual(self.product.vuma_selling_ex_vat, 130.0)
        self.assertAlmostEqual(self.product.vuma_selling_inc_vat, 149.5)
        self.product.write({'vuma_selling_inc_vat': 149.5})
        self.assertAlmostEqual(self.product.vuma_selling_ex_vat, 130.0)
        self.assertAlmostEqual(self.product.vuma_markup_value, 30.0)
        self.assertAlmostEqual(self.product.vuma_markup_percent, 30.0)

    def test_zero_rated_items_have_no_vat_in_the_inclusive_price(self):
        product = self._new_product(taxes_id=[Command.set(self.zero.ids)])
        product.write({'vuma_markup_percent': 30.0})
        self.assertAlmostEqual(product.vuma_selling_ex_vat, 130.0)
        self.assertAlmostEqual(product.vuma_selling_inc_vat, 130.0)

    def test_a_zero_cost_does_not_divide_by_zero(self):
        product = self._new_product(vuma_gross_cost=0.0)
        product.write({'vuma_selling_inc_vat': 115.0})
        self.assertAlmostEqual(product.vuma_selling_ex_vat, 100.0)
        self.assertAlmostEqual(product.vuma_markup_percent, 0.0)
        self.assertAlmostEqual(product.list_price, 100.0)

    def test_zeroing_the_cost_clears_the_stale_sales_and_cost_price(self):
        self.product.write({'vuma_markup_percent': 30.0})
        self.assertAlmostEqual(self.product.list_price, 130.0)
        self.assertAlmostEqual(self.product.standard_price, 100.0)
        self.product.write({'vuma_gross_cost': 0.0})
        self.assertAlmostEqual(self.product.vuma_nett_cost, 0.0)
        self.assertAlmostEqual(
            self.product.list_price, 0.0,
            msg='Sales Price kept a stale price after the cost went to zero')
        self.assertAlmostEqual(
            self.product.standard_price, 0.0,
            msg='Cost kept a stale value after the nett cost went to zero')

    def test_negative_cost_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.product.write({'vuma_gross_cost': -1.0})
        with self.assertRaises(ValidationError):
            self.product.write({'vuma_transport_cost': -1.0})
        with self.assertRaises(ValidationError):
            self.product.write({'vuma_import_duty_percent': -1.0})

    def test_a_negative_selling_price_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.product.write({'vuma_markup_percent': -200.0})
        self.assertGreaterEqual(self.product.vuma_selling_ex_vat, 0.0)
        self.assertGreaterEqual(self.product.vuma_selling_inc_vat, 0.0)

    def test_discount_caps_are_between_0_and_100(self):
        with self.assertRaises(ValidationError):
            self.product.write({'vuma_max_discount_percent': 101.0})
        partner = self.env['res.partner'].create({'name': 'PR Cap Range'})
        with self.assertRaises(ValidationError):
            partner.write({'vuma_max_discount_percent': -1.0})

    # ------------------------------------------------------------ price rows

    def test_a_price_row_matches_the_base_price_at_the_same_markup(self):
        self.product.write({'vuma_markup_percent': 30.0})
        row = self._row(vuma_markup_percent=30.0)
        self.assertAlmostEqual(
            row.vuma_selling_ex_vat, self.product.vuma_selling_ex_vat)
        self.assertAlmostEqual(
            row.vuma_selling_inc_vat, self.product.vuma_selling_inc_vat)

    def test_row_landed_cost_follows_the_pack_and_a_cost_change(self):
        pack = self.env['vuma.product.pack.line'].create({
            'template_id': self.product.id,
            'name': 'PR 6 Pack',
            'pack_qty': 6.0,
            'pack_uom_id': self.unit.id,
        })
        row = self._row(pack_line_id=pack.id, vuma_markup_percent=30.0)
        self.assertAlmostEqual(row.landed_cost, 600.0)
        # The pack itself changes: the row must price the new pack.
        pack.write({'pack_qty': 12.0})
        row.invalidate_recordset()
        self.assertAlmostEqual(
            row.landed_cost, 1200.0,
            msg='A changed pack size left the row pricing the old size')
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 1560.0)
        # A cost change on the Costing tab moves the row as well.
        self.product.write({'vuma_transport_cost': 10.0})
        row.invalidate_recordset()
        self.assertAlmostEqual(row.landed_cost, 1320.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 1716.0)

    def test_price_rows_do_not_move_the_products_sales_price(self):
        self.product.write({'vuma_markup_percent': 30.0})
        before = self.product.list_price
        self._row(vuma_selling_inc_vat=9999.0)
        self.assertAlmostEqual(self.product.list_price, before)

    def test_landed_cost_cannot_be_typed(self):
        row = self._row(vuma_markup_percent=30.0)
        self.assertAlmostEqual(row.landed_cost, 100.0)
        row.write({'landed_cost': 1.0})
        self.assertAlmostEqual(
            row.landed_cost, 100.0,
            msg='The computed landed cost was overwritten')

    def test_a_mass_assignment_of_all_figures_is_solved_back(self):
        row = self._row(vuma_markup_percent=30.0)
        row.write({
            'vuma_markup_percent': 50.0,
            'vuma_markup_value': 999.0,
            'vuma_selling_ex_vat': 999.0,
            'vuma_selling_inc_vat': 999.0,
            'vuma_pricing_driver': False,
        })
        self.assertAlmostEqual(row.vuma_markup_percent, 50.0)
        self.assertAlmostEqual(row.vuma_markup_value, 50.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 150.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 172.5)

    # --------------------------------------------------------- financials

    def test_quotation_and_invoice_totals_with_vat_and_discount(self):
        self.product.write({'vuma_markup_percent': 30.0})
        self.assertAlmostEqual(self.product.list_price, 130.0)
        partner = self.env['res.partner'].create({'name': 'PR Invoice Buyer'})
        order = self._order(partner=partner, qty=2.0, discount=10.0)
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 130.0)
        self.assertAlmostEqual(line.price_subtotal, 234.0)
        self.assertAlmostEqual(line.price_tax, 35.1)
        order.action_confirm()
        order._create_invoices()
        invoice = order.invoice_ids
        self.assertEqual(len(invoice), 1)
        invoice.action_post()
        self.assertEqual(invoice.state, 'posted')
        self.assertAlmostEqual(invoice.amount_untaxed, 234.0)
        self.assertAlmostEqual(invoice.amount_tax, 35.1)
        self.assertAlmostEqual(invoice.amount_total, 269.1)

    def test_a_tax_inclusive_product_invoices_at_the_shelf_price(self):
        self.product.write({
            'taxes_id': [Command.set(self.vat_incl.ids)],
            'vuma_markup_percent': 30.0,
        })
        # With VAT inside the price, Odoo's Sales Price is the shelf price.
        self.assertAlmostEqual(self.product.list_price, 149.5)
        order = self._order(qty=2.0)
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 149.5)
        self.assertAlmostEqual(line.price_subtotal, 260.0)
        self.assertAlmostEqual(line.price_tax, 39.0)
        order.action_confirm()
        order._create_invoices()
        invoice = order.invoice_ids
        invoice.action_post()
        self.assertAlmostEqual(invoice.amount_untaxed, 260.0)
        self.assertAlmostEqual(invoice.amount_tax, 39.0)
        self.assertAlmostEqual(invoice.amount_total, 299.0)

    def test_discount_cap_is_enforced_when_writing_after_create(self):
        self.product.vuma_max_discount_percent = 10.0
        order = self._order()
        line = order.order_line
        self.assertAlmostEqual(line.discount, 0.0)
        with self.assertRaises(ValidationError):
            line.write({'discount': 11.0})
        line.write({'discount': 10.0})
        self.assertAlmostEqual(line.discount, 10.0)

    def test_discount_cap_cannot_be_walked_around_with_a_lower_unit_price(self):
        self.product.vuma_max_discount_percent = 10.0
        order = self._order()
        line = order.order_line
        self.assertAlmostEqual(line.price_unit, 100.0)
        # 50 is a 50% cut: more than the 10% cap even though discount is 0.
        with self.assertRaises(ValidationError):
            line.write({'price_unit': 50.0, 'discount': 0.0})
        # 95 is exactly a 5% cut and is allowed.
        line.write({'price_unit': 95.0, 'discount': 0.0})
        self.assertAlmostEqual(line.price_unit, 95.0)

    def test_discount_cap_polices_extra_cuts_on_a_pricelist_line(self):
        """The pricelist discount is the baseline; extra cuts still count."""
        self.product.vuma_max_discount_percent = 10.0
        pricelist = self.env['product.pricelist'].create({
            'name': 'PR Ten Percent Off',
            'item_ids': [Command.create({
                'applied_on': '1_product',
                'product_tmpl_id': self.product.id,
                'compute_price': 'discount',
                'price_discount': 10.0,
            })],
        })
        partner = self.env['res.partner'].create({'name': 'PR Ten Off Buyer'})
        order = self._order(partner=partner, pricelist=pricelist)
        line = order.order_line
        # The configured 10% is management's price and is not capped. Odoo
        # may show it in the discount field or fold it into the unit price,
        # so measure the net priced result.
        self.assertAlmostEqual(
            line.price_unit * (1.0 - line.discount / 100.0), 90.0)
        kept = 1.0 - line.discount / 100.0
        # Another 11.1% off the configured 90 (80 / 90) is over the 10% cap.
        with self.assertRaises(ValidationError):
            line.write({'price_unit': 80.0 / kept})
        # Another 5% off 90 (85.50 / 90) is within it.
        line.write({'price_unit': 85.5 / kept})
        self.assertAlmostEqual(
            line.price_unit * (1.0 - line.discount / 100.0), 85.5)

    def test_changing_to_a_stricter_customer_rechecks_the_lines(self):
        loose = self.env['res.partner'].create({'name': 'PR Loose'})
        strict = self.env['res.partner'].create({
            'name': 'PR Strict',
            'vuma_max_discount_percent': 5.0,
        })
        order = self._order(partner=loose, discount=20.0)
        with self.assertRaises(ValidationError):
            order.write({'partner_id': strict.id})


@tagged('post_install', '-at_install')
class VumaProductionSecurityTest(TransactionCase):
    """Who may read the price tables and who may change the caps."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rep_group = cls.env.ref('sales_team.group_sale_salesman')
        cls.ops_group = cls.env.ref('vuma_retail_ops.group_vuma_ops_manager')
        cls.rep = cls.env['res.users'].create({
            'name': 'PR Sales Rep',
            'login': 'pr_sales_rep',
            'email': 'pr_sales_rep@example.com',
            'group_ids': [Command.set([cls.rep_group.id])],
        })
        cls.manager = cls.env['res.users'].create({
            'name': 'PR Ops Manager',
            'login': 'pr_ops_manager',
            'email': 'pr_ops_manager@example.com',
            'group_ids': [Command.set([cls.ops_group.id])],
        })
        cls.portal = cls.env['res.users'].create({
            'name': 'PR Portal',
            'login': 'pr_portal',
            'email': 'pr_portal@example.com',
            'group_ids': [Command.set([
                cls.env.ref('base.group_portal').id])],
        })
        cls.product = cls.env['product.template'].create({
            'name': 'PR Secured Item',
            'type': 'consu',
            'vuma_gross_cost': 100.0,
        })
        cls.intercompany = cls.env.ref(
            'vuma_retail_ops.price_list_intercompany')
        cls.tag = cls.env.ref(
            'vuma_retail_ops.partner_category_intercompany')

    # ---------------------------------------------------------------- helpers

    def _set(self, user, code, allowed):
        function = self.env['vuma.function'].sudo().search(
            [('code', '=', code)], limit=1)
        self.assertTrue(function, 'Missing function %s' % code)
        row = self.env['vuma.function.access'].sudo().search([
            ('user_id', '=', user.id),
            ('function_id', '=', function.id),
        ], limit=1)
        if not row:
            row = self.env['vuma.function.access'].sudo().create({
                'user_id': user.id,
                'function_id': function.id,
            })
        row.sudo().allowed = allowed

    # -------------------------------------------------------------- reading

    def test_price_lists_are_closed_to_portal_and_public(self):
        for user in (self.portal, self.env.ref('base.public_user')):
            with self.assertRaises(AccessError):
                self.env['vuma.price.list'].with_user(user).search([])
            with self.assertRaises(AccessError):
                self.env['vuma.product.price.line'].with_user(user).search([])

    def test_an_internal_user_may_read_but_not_configure_price_lists(self):
        PriceList = self.env['vuma.price.list'].with_user(self.rep)
        self.assertEqual(len(PriceList.search([])), 3)
        with self.assertRaises(AccessError):
            PriceList.create({'name': 'PR Rogue List', 'code': 'pr_rogue'})

    def test_price_rows_follow_the_product_company(self):
        other = self.env['res.company'].search(
            [('id', '!=', self.env.company.id)], limit=1)
        self.assertTrue(other, 'The test database needs a second company')
        other_product = self.env['product.template'].create({
            'name': 'PR Other Company Item',
            'type': 'consu',
            'company_id': other.id,
        })
        row = self.env['vuma.product.price.line'].create({
            'template_id': other_product.id,
            'price_list_id': self.env.ref(
                'vuma_retail_ops.price_list_account').id,
            'min_qty': 1.0,
            'vuma_markup_percent': 30.0,
        })
        single = self.env['res.users'].create({
            'name': 'PR Single Company',
            'login': 'pr_single_company',
            'email': 'pr_single_company@example.com',
            'group_ids': [Command.set([self.rep_group.id])],
            'company_id': self.env.company.id,
            'company_ids': [Command.set([self.env.company.id])],
        })
        visible = self.env['vuma.product.price.line'].with_user(
            single).search([])
        self.assertNotIn(
            row.id, visible.ids,
            'A single-company user could read the other company\'s prices')

    def test_the_access_table_is_administrator_only(self):
        with self.assertRaises(AccessError):
            self.env['vuma.function.access'].with_user(self.rep).search([])
        with self.assertRaises(AccessError):
            self.env['vuma.function'].with_user(self.rep).create({
                'name': 'Rogue', 'code': 'action.rogue'})

    # --------------------------------------------------------------- writing

    def test_revoking_price_edit_blocks_the_customer_cap_and_lists(self):
        partner = self.env['res.partner'].create({'name': 'PR Guarded'})
        self._set(self.rep, PRICE, False)
        with self.assertRaises(AccessError):
            partner.with_user(self.rep).write({
                'vuma_max_discount_percent': 90.0})
        with self.assertRaises(AccessError):
            partner.with_user(self.rep).write({
                'vuma_allowed_price_list_ids': [Command.set(
                    self.intercompany.ids)]})
        self._set(self.rep, PRICE, True)
        partner.with_user(self.rep).write({
            'vuma_max_discount_percent': 10.0})
        self.assertAlmostEqual(partner.vuma_max_discount_percent, 10.0)

    def test_revoking_price_edit_blocks_the_product_cap(self):
        self._set(self.manager, PRICE, False)
        with self.assertRaises(AccessError):
            self.product.with_user(self.manager).write({
                'vuma_max_discount_percent': 80.0})
        self._set(self.manager, PRICE, True)

    def test_revoking_price_edit_blocks_creating_a_price_row(self):
        self._set(self.manager, PRICE, False)
        with self.assertRaises(AccessError):
            self.env['vuma.product.price.line'].with_user(
                self.manager).create({
                    'template_id': self.product.id,
                    'price_list_id': self.env.ref(
                        'vuma_retail_ops.price_list_account').id,
                    'min_qty': 1.0,
                    'vuma_markup_percent': 30.0,
                })
        self._set(self.manager, PRICE, True)
        row = self.env['vuma.product.price.line'].with_user(
            self.manager).create({
                'template_id': self.product.id,
                'price_list_id': self.env.ref(
                    'vuma_retail_ops.price_list_account').id,
                'min_qty': 1.0,
                'vuma_markup_percent': 30.0,
            })
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 130.0)

    def test_revoking_price_edit_blocks_a_self_granted_intercompany_list(self):
        partner = self.env['res.partner'].create({'name': 'PR Wannabe Store'})
        self._set(self.rep, PRICE, False)
        # Even the tag itself cannot be added without the price permission.
        with self.assertRaises(AccessError):
            partner.with_user(self.rep).write({
                'category_id': [Command.link(self.tag.id)]})
        # And the list is refused once someone else tags the partner.
        partner.write({'category_id': [Command.link(self.tag.id)]})
        with self.assertRaises(AccessError):
            partner.with_user(self.rep).write({
                'vuma_allowed_price_list_ids': [Command.set(
                    (self.env.ref('vuma_retail_ops.price_list_cod')
                     | self.env.ref('vuma_retail_ops.price_list_account')
                     | self.intercompany).ids)]})
        self._set(self.rep, PRICE, True)

    def test_a_fake_intercompany_tag_does_not_count(self):
        fake = self.env['res.partner.category'].create({
            'name': 'Intercompany'})
        partner = self.env['res.partner'].create({'name': 'PR Fake Store'})
        partner.write({'category_id': [Command.link(fake.id)]})
        with self.assertRaises(ValidationError):
            partner.write({'vuma_allowed_price_list_ids': [Command.set(
                (self.env.ref('vuma_retail_ops.price_list_cod')
                 | self.env.ref('vuma_retail_ops.price_list_account')
                 | self.intercompany).ids)]})

    # ----------------------------------------------------------------- input

    def test_a_sql_style_search_string_is_data_not_code(self):
        PriceList = self.env['vuma.price.list']
        hostile = "'); DROP TABLE vuma_price_list; --"
        PriceList.create({'name': hostile, 'code': 'pr_hostile'})
        found = PriceList.search([('name', '=', hostile)])
        self.assertEqual(len(found), 1)
        # The table is still there and the model still works.
        self.assertGreaterEqual(PriceList.search_count([]), 4)
