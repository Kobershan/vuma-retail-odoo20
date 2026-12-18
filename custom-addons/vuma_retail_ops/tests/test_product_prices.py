# -*- coding: utf-8 -*-
"""The Prices tab: price-list rows, landed cost per pack, and the caps.

Covers the row solver (one of Markup %, Markup Value, Selling excl VAT or
Selling incl VAT is typed, the other three follow it off the landed cost),
the landed cost that is read off the Costing tab and multiplied by the
packaging's unit size, the stricter-of-the-two maximum discount, and the
Intercompany price list being reserved for partners tagged Intercompany.
"""
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class VumaProductPricesTest(TransactionCase):

    @classmethod
    def _tax(cls, name, price_include_override):
        return cls.env['account.tax'].create({
            'name': name,
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'company_id': cls.company.id,
            'price_include_override': price_include_override,
        })

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.account_price_include = 'tax_excluded'
        cls.unit = cls.env.ref('uom.product_uom_unit')
        cls.vat = cls._tax('Vuma Prices VAT', 'tax_excluded')
        cls.vat_incl = cls._tax('Vuma Prices VAT Incl', 'tax_included')
        cls.product = cls.env['product.template'].create({
            'name': 'Priced Item',
            'taxes_id': [Command.set(cls.vat.ids)],
            'vuma_gross_cost': 100.0,
        })
        cls.cod = cls.env.ref('vuma_retail_ops.price_list_cod')
        cls.account = cls.env.ref('vuma_retail_ops.price_list_account')
        cls.intercompany = cls.env.ref(
            'vuma_retail_ops.price_list_intercompany')
        cls.intercompany_tag = cls.env.ref(
            'vuma_retail_ops.partner_category_intercompany')

    def _row(self, **vals):
        values = {
            'template_id': self.product.id,
            'price_list_id': self.account.id,
            'min_qty': 1.0,
        }
        values.update(vals)
        return self.env['vuma.product.price.line'].create(values)

    # ------------------------------------------------------------ the figures

    def test_markup_percent_solves_the_row(self):
        row = self._row(vuma_markup_percent=30.0)
        self.assertEqual(row.vuma_pricing_driver, 'vuma_markup_percent')
        self.assertAlmostEqual(row.landed_cost, 100.0)
        self.assertAlmostEqual(row.vuma_markup_value, 30.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 130.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 149.5)

    def test_selling_incl_vat_pins_the_row(self):
        row = self._row(vuma_selling_inc_vat=149.5)
        self.assertEqual(row.vuma_pricing_driver, 'vuma_selling_inc_vat')
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 130.0)
        self.assertAlmostEqual(row.vuma_markup_value, 30.0)
        self.assertAlmostEqual(row.vuma_markup_percent, 30.0)

    def test_markup_value_pins_the_row(self):
        row = self._row(vuma_markup_value=50.0)
        self.assertEqual(row.vuma_pricing_driver, 'vuma_markup_value')
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 150.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 172.5)
        self.assertAlmostEqual(row.vuma_markup_percent, 50.0)

    def test_selling_ex_vat_follows_the_typing(self):
        row = self._row(vuma_markup_percent=30.0)
        row.write({'vuma_selling_ex_vat': 200.0})
        self.assertEqual(row.vuma_pricing_driver, 'vuma_selling_ex_vat')
        self.assertAlmostEqual(row.vuma_markup_value, 100.0)
        self.assertAlmostEqual(row.vuma_markup_percent, 100.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 230.0)

    def test_a_cost_change_moves_every_row(self):
        row = self._row(vuma_markup_percent=30.0)
        self.product.write({'vuma_gross_cost': 200.0})
        row.invalidate_recordset()
        self.assertAlmostEqual(row.landed_cost, 200.0)
        self.assertAlmostEqual(row.vuma_markup_value, 60.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 260.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 299.0)

    def test_the_form_solves_a_row_as_it_is_typed(self):
        with Form(self.product) as form:
            with form.vuma_price_line_ids.new() as row:
                row.vuma_markup_percent = 30.0
                self.assertAlmostEqual(row.landed_cost, 100.0, places=2)
                self.assertAlmostEqual(row.vuma_selling_inc_vat, 149.5, places=2)
                # Typing a different figure moves the pin to it.
                row.vuma_selling_ex_vat = 200.0
                self.assertAlmostEqual(row.vuma_markup_percent, 100.0, places=4)
                self.assertAlmostEqual(row.vuma_selling_inc_vat, 230.0, places=2)
            form.save()
        self.product.invalidate_recordset(['vuma_price_line_ids'])
        line = self.product.vuma_price_line_ids
        self.assertEqual(len(line), 1)
        self.assertEqual(line.vuma_pricing_driver, 'vuma_selling_ex_vat')
        self.assertAlmostEqual(line.vuma_selling_ex_vat, 200.0, places=2)
        self.assertAlmostEqual(line.vuma_markup_value, 100.0, places=2)

    def test_the_base_price_still_writes_the_sales_price(self):
        # Prices exclude VAT here, so Odoo's Sales Price takes the
        # VAT-exclusive figure rather than taxing a price twice.
        self.product.write({'vuma_markup_percent': 30.0})
        self.assertAlmostEqual(self.product.vuma_selling_inc_vat, 149.5)
        self.assertAlmostEqual(self.product.list_price, 130.0)
        # With the tax inside the price, the shelf price is written instead.
        self.product.write({
            'taxes_id': [Command.set(self.vat_incl.ids)],
        })
        self.assertAlmostEqual(self.product.vuma_selling_inc_vat, 149.5)
        self.assertAlmostEqual(self.product.list_price, 149.5)

    # --------------------------------------------------------- landed cost

    def test_landed_cost_follows_the_packaging(self):
        pack = self.env['vuma.product.pack.line'].create({
            'template_id': self.product.id,
            'name': '6 Pack',
            'pack_qty': 6.0,
            'pack_uom_id': self.unit.id,
        })
        row = self._row(pack_line_id=pack.id, vuma_markup_percent=30.0)
        self.assertAlmostEqual(row.units, 6.0)
        self.assertAlmostEqual(row.landed_cost, 600.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 780.0)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 897.0)

    def test_the_unit_size_is_what_the_cost_is_multiplied_by(self):
        row = self._row(units=24.0, vuma_markup_percent=50.0)
        self.assertAlmostEqual(row.landed_cost, 2400.0)
        self.assertAlmostEqual(row.vuma_selling_ex_vat, 3600.0)

    def test_landed_cost_is_not_writable(self):
        row = self._row()
        self.assertTrue(row._fields['landed_cost'].readonly)

    # ------------------------------------------------------------ the caps

    def test_the_stricter_discount_cap_wins(self):
        self.product.vuma_max_discount_percent = 10.0
        partner = self.env['res.partner'].create({
            'name': 'Upfront Payer',
            'vuma_max_discount_percent': 5.0,
        })
        product = self.product.product_variant_id
        with self.assertRaises(ValidationError):
            self.env['sale.order'].create({
                'partner_id': partner.id,
                'order_line': [Command.create({
                    'product_id': product.id,
                    'discount': 8.0,
                })],
            })
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'discount': 5.0,
            })],
        })
        self.assertAlmostEqual(order.order_line.discount, 5.0)

    def test_only_the_product_cap_applies_when_the_customer_has_none(self):
        self.product.vuma_max_discount_percent = 15.0
        partner = self.env['res.partner'].create({'name': 'No Customer Cap'})
        product = self.product.product_variant_id
        with self.assertRaises(ValidationError):
            self.env['sale.order'].create({
                'partner_id': partner.id,
                'order_line': [Command.create({
                    'product_id': product.id,
                    'discount': 20.0,
                })],
            })

    def test_no_caps_means_no_limit(self):
        partner = self.env['res.partner'].create({'name': 'Bargain Hunter'})
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({
                'product_id': self.product.product_variant_id.id,
                'discount': 40.0,
            })],
        })
        self.assertAlmostEqual(order.order_line.discount, 40.0)

    # -------------------------------------------------------- price lists

    def test_every_customer_starts_with_cod_and_account(self):
        partner = self.env['res.partner'].create({'name': 'New Customer'})
        self.assertEqual(
            partner.vuma_allowed_price_list_ids,
            self.cod | self.account)

    def test_intercompany_list_needs_the_intercompany_tag(self):
        partner = self.env['res.partner'].create({'name': 'Own Store'})
        with self.assertRaises(ValidationError):
            partner.write({
                'vuma_allowed_price_list_ids': [Command.set(
                    (self.cod | self.account | self.intercompany).ids)],
            })
        partner.write({
            'category_id': [Command.link(self.intercompany_tag.id)],
        })
        partner.write({
            'vuma_allowed_price_list_ids': [Command.set(
                (self.cod | self.account | self.intercompany).ids)],
        })
        self.assertIn(self.intercompany, partner.vuma_allowed_price_list_ids)

    def test_a_price_row_can_use_any_list(self):
        row = self._row(price_list_id=self.intercompany.id)
        self.assertEqual(row.price_list_id, self.intercompany)

    def test_a_new_row_defaults_to_the_account_list(self):
        row = self.env['vuma.product.price.line'].create({
            'template_id': self.product.id,
            'min_qty': 1.0,
            'vuma_markup_percent': 30.0,
        })
        self.assertEqual(row.price_list_id, self.account)
        self.assertAlmostEqual(row.vuma_selling_inc_vat, 149.5)
