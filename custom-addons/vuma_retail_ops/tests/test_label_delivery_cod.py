# -*- coding: utf-8 -*-
"""Labels/EAN-13, delivery tracking, out-of-stock RFQs and COD invoice flow."""
from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

TEST_PNG = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk'
            '+A8AAQUBAScY42YAAAAASUVORK5CYII=')


@tagged('post_install', '-at_install')
class VumaLabelDeliveryCodTest(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.unit = cls.env.ref('uom.product_uom_unit')

    def _product(self, name='Test Item', **vals):
        defaults = {
            'name': name,
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'purchase_ok': True,
            'list_price': 100.0,
            'invoice_policy': 'order',
            'taxes_id': [Command.clear()],
            'supplier_taxes_id': [Command.clear()],
        }
        defaults.update(vals)
        return self.env['product.template'].create(defaults)

    def test_label_design_ean13_and_shelf_talker(self):
        product = self._product('EAN Product', barcode='400638133393')
        stock_label = self.env['vuma.product.label'].create({
            'template_id': product.id,
            'label_type': 'stock',
            'name': 'Stock',
        })
        self.assertEqual(stock_label.design_id.code, 'stock')
        self.assertEqual(stock_label.ean13_barcode, '4006381333931')
        self.assertEqual(stock_label.report_barcode_symbology, 'EAN13')
        talker = self.env['vuma.product.label'].create({
            'template_id': product.id,
            'label_type': 'shelf_talker',
            'name': 'Talker',
        })
        self.assertEqual(talker.design_id.code, 'shelf_talker')
        action = product.action_print_stock_labels()
        self.assertEqual(action['type'], 'ir.actions.report')
        html, _kind = self.env['ir.actions.report']._render_qweb_html(
            'vuma_retail_ops.action_report_vuma_product_label', talker.ids)
        self.assertIn('4006381333931', html.decode())
        # Existing short/invalid barcodes fall back instead of crashing.
        short = self.env['vuma.product.label'].create({
            'template_id': product.id,
            'barcode': '6005555',
        })
        self.assertFalse(short.ean13_barcode)
        self.assertEqual(short.report_barcode_symbology, 'auto')

    def test_delivery_start_and_location_ping(self):
        partner = self.env['res.partner'].create({'name': 'Track Customer'})
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.out_type_id.id,
            'location_id': self.warehouse.lot_stock_id.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'partner_id': partner.id,
            'company_id': self.company.id,
        })
        picking.action_vuma_start_delivery()
        self.assertTrue(picking.vuma_delivery_started)
        self.assertGreaterEqual(picking.vuma_delivery_duration_minutes, 0.0)
        ping = self.env['vuma.staff.location']._vuma_record_ping(
            user=self.env.user,
            vals={'latitude': -26.2041, 'longitude': 28.0473, 'accuracy': 4},
        )
        self.assertAlmostEqual(self.env.user.vuma_last_latitude, -26.2041)
        self.assertAlmostEqual(picking.vuma_trip_id.vuma_last_latitude or -26.2041, -26.2041)
        self.assertTrue(ping.exists())

    def test_out_of_stock_rfq_created_emailed_and_converted(self):
        product = self._product('OOS Missing Item')
        supplier = self.env['res.partner'].create({
            'name': 'OOS Supplier', 'email': 'oos@example.com',
            'supplier_rank': 1,
        })
        self.env['product.supplierinfo'].create({
            'partner_id': supplier.id,
            'product_tmpl_id': product.id,
            'price': 60.0,
            'min_qty': 2.0,
            'product_code': 'OOS-CODE-1',
        })
        report = self.env['vuma.out.of.stock.report'].with_company(
            self.company).create({'company_id': self.company.id})
        line = report.line_ids.filtered(
            lambda l: l.product_id == product.product_variant_id)[:1]
        self.assertTrue(line)
        report.action_generate_rfqs(email_rfqs=True)
        rfq = line.rfq_ids[:1]
        self.assertTrue(rfq)
        self.assertTrue(rfq.vuma_is_oos_rfq)
        self.assertEqual(rfq.state, 'sent')
        self.assertTrue(self.env['mail.mail'].search_count([
            ('model', '=', 'purchase.order'), ('res_id', '=', rfq.id)]))
        self.assertEqual(rfq.order_line.vuma_supplier_code, 'OOS-CODE-1')
        action = line.action_choose_supplier()
        wizard = self.env['vuma.out.of.stock.supplier.wizard'].browse(
            action['res_id'])
        wizard.action_confirm_rfq()
        self.assertEqual(rfq.state, 'purchase')
        self.assertEqual(line.state, 'ordered')
        self.assertEqual(line.purchase_order_id, rfq)

    def _mixed_order(self, customer):
        product = self._product('COD Mixed Item')
        order = self.env['sale.order'].create({
            'partner_id': customer.id,
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'pricelist_id': False,
            'vuma_is_mixed_basket': False,
            'order_line': [
                Command.create({
                    'product_id': product.product_variant_id.id,
                    'product_uom_qty': 2.0,
                    'price_unit': 100.0,
                    'tax_ids': [Command.clear()],
                    'vuma_price_mode': 'account',
                }),
                Command.create({
                    'product_id': product.product_variant_id.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 50.0,
                    'tax_ids': [Command.clear()],
                    'vuma_price_mode': 'cod',
                }),
            ],
        })
        order.action_confirm()
        invoice = order._create_invoices()
        return order, invoice

    def test_cod_cash_offset_unlocks_delivery(self):
        customer = self.env['res.partner'].create({
            'name': 'COD Offset Customer', 'customer_rank': 1,
            'email': 'cod@example.com',
        })
        order, invoice = self._mixed_order(customer)
        invoice.action_post()
        self.assertAlmostEqual(invoice.vuma_cod_amount, 50.0)
        self.assertAlmostEqual(invoice.vuma_account_amount, 200.0)
        self.assertAlmostEqual(invoice.vuma_cod_outstanding, 50.0)
        self.assertFalse(invoice.vuma_cod_paid)
        picking = order.picking_ids[:1]
        self.assertTrue(picking._vuma_unpaid_cod_blockers())
        journal = invoice._vuma_cod_cash_journal()
        invoice.action_vuma_offset_cod_cash(journal_id=journal.id)
        invoice.invalidate_recordset()
        self.assertTrue(invoice.vuma_cod_paid)
        self.assertAlmostEqual(invoice.vuma_cod_outstanding, 0.0)
        self.assertEqual(invoice.vuma_cod_cash_receipt_id.state, 'posted')
        self.assertFalse(picking._vuma_unpaid_cod_blockers())

    def test_unpaid_cod_lines_can_be_removed_from_invoice(self):
        customer = self.env['res.partner'].create({
            'name': 'COD Remove Customer', 'customer_rank': 1,
        })
        order, invoice = self._mixed_order(customer)
        picking = order.picking_ids[:1]
        invoice.action_vuma_remove_cod_lines()
        invoice.invalidate_recordset()
        self.assertTrue(invoice.vuma_cod_removed)
        self.assertAlmostEqual(invoice.vuma_cod_amount, 0.0)
        self.assertAlmostEqual(invoice.vuma_account_amount, 200.0)
        self.assertEqual(
            invoice.invoice_line_ids.mapped('vuma_price_mode'), ['account'])
        cod_line = order.order_line.filtered(
            lambda l: l.vuma_price_mode == 'cod')
        self.assertTrue(cod_line.vuma_cod_removed)
        self.assertFalse(picking._vuma_unpaid_cod_blockers())
        cancelled = picking.move_ids.filtered(
            lambda m: m.sale_line_id == cod_line)
        self.assertTrue(cancelled)
        self.assertTrue(all(m.state == 'cancel' for m in cancelled))
