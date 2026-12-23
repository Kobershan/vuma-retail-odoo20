# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_quality_compliance')
class TestQualityCompliance(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.partner = self.env['res.partner'].create({'name': 'QC Supplier'})
        self.product = self.env['product.product'].create({
            'name': 'QC Product', 'type': 'consu', 'is_storable': True,
        })
        self.lot = self.env['stock.lot'].create({
            'name': 'LOT-QC-1', 'product_id': self.product.id,
            'company_id': self.company.id,
        })
        self.template = self.env['vuma.qc.template'].create({
            'name': 'Incoming Check',
            'inspection_type': 'incoming',
            'line_ids': [
                (0, 0, {'name': 'Packaging intact', 'check_type': 'boolean'}),
                (0, 0, {'name': 'Temperature', 'check_type': 'numeric',
                        'min_value': 0.0, 'max_value': 5.0}),
            ],
        })

    def test_inspection_pass_and_ncr(self):
        inspection = self.env['vuma.qc.inspection'].create({
            'template_id': self.template.id,
            'inspection_type': 'incoming',
            'product_id': self.product.id,
            'lot_id': self.lot.id,
        })
        self.assertEqual(len(inspection.line_ids), 2)
        bool_line = inspection.line_ids.filtered(lambda l: l.check_type == 'boolean')
        num_line = inspection.line_ids.filtered(lambda l: l.check_type == 'numeric')
        bool_line.result_bool = True
        num_line.result_num = 4.0
        self.assertTrue(bool_line.passed)
        self.assertTrue(num_line.passed)
        inspection.action_pass()
        self.assertEqual(inspection.state, 'passed')
        self.assertEqual(self.lot.vuma_qc_state, 'released')

        # Fail an inspection and check lot hold + NCR creation.
        failed = self.env['vuma.qc.inspection'].create({
            'template_id': self.template.id,
            'inspection_type': 'incoming',
            'product_id': self.product.id,
            'lot_id': self.lot.id,
        })
        failed.action_start()
        failed.action_fail()
        self.assertEqual(failed.state, 'failed')
        self.assertEqual(self.lot.vuma_qc_state, 'hold')
        failed.action_create_ncr()
        self.assertTrue(self.env['vuma.ncr'].search([
            ('inspection_id', '=', failed.id)]))
        ncr = self.env['vuma.ncr'].search([('inspection_id', '=', failed.id)])
        ncr.action_open()
        self.assertRaises(Exception, ncr.action_investigate)
        ncr.root_cause = 'Cold chain break'
        ncr.action_investigate()
        self.assertEqual(ncr.state, 'corrective')
        ncr.capa_action = 'Calibrate fridge'
        ncr.action_close()
        self.assertEqual(ncr.state, 'closed')

    def test_cold_chain_excursion(self):
        device = self.env['vuma.cold.chain.device'].create({
            'name': 'Fridge 1', 'min_temp': 0.0, 'max_temp': 5.0,
        })
        ok = self.env['vuma.temperature.log'].create({
            'device_id': device.id, 'temperature': 3.0,
        })
        self.assertFalse(ok.excursion)
        bad = self.env['vuma.temperature.log'].create({
            'device_id': device.id, 'temperature': 9.0,
        })
        self.assertTrue(bad.excursion)
        self.assertEqual(bad.state, 'excursion')
        bad.action_create_ncr()
        self.assertTrue(bad.ncr_id)
        bad.action_resolve()
        self.assertEqual(bad.state, 'resolved')

    def test_supplier_compliance_document(self):
        from datetime import date, timedelta
        doc = self.env['vuma.supplier.compliance.doc'].create({
            'name': 'Tax clearance',
            'partner_id': self.partner.id,
            'doc_type': 'tax_clearance',
            'expiry_date': date.today() + timedelta(days=10),
        })
        self.assertEqual(doc.state, 'expiring')
        doc.action_verify()
        self.assertTrue(doc.verified_by_id)
        self.env['vuma.supplier.compliance.doc']._cron_supplier_document_alerts()
        self.assertTrue(doc.last_alert_date)

    def test_customs_declaration(self):
        declaration = self.env['vuma.customs.declaration'].create({
            'supplier_id': self.partner.id,
            'bill_of_entry': 'BOE-123',
            'declaration_date': '2026-06-01',
            'customs_value': 100000.0,
            'duty_amount': 10000.0,
        })
        self.assertTrue(declaration.name.startswith('CUS/'))
        declaration.action_submit()
        declaration.action_clear()
        declaration.action_mark_paid()
        self.assertEqual(declaration.state, 'paid')

    def test_product_compliance_fields(self):
        self.product.product_tmpl_id.write({
            'vuma_hs_code': '2106.90',
            'vuma_allergens': 'Milk',
            'vuma_storage_temp_max': 5.0,
        })
        self.assertEqual(self.product.product_tmpl_id.vuma_hs_code, '2106.90')
