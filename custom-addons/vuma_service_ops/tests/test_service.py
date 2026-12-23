# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_service_ops')
class TestServiceOps(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.partner = self.env['res.partner'].create({'name': 'Service Customer'})
        self.product = self.env['product.product'].create({
            'name': 'Service widget', 'type': 'consu', 'list_price': 500.0,
            'taxes_id': [(6, 0, [])],
        })

    def test_ticket_sla_lifecycle(self):
        ticket = self.env['vuma.service.ticket'].create({
            'partner_id': self.partner.id,
            'subject': 'Fridge not cooling',
            'priority': '3',
        })
        self.assertTrue(ticket.sla_due)
        self.assertFalse(ticket.sla_breached)
        ticket.action_start()
        self.assertEqual(ticket.state, 'in_progress')
        self.assertRaises(Exception, ticket.action_resolve)
        ticket.resolution = 'Re-gassed compressor'
        ticket.action_resolve()
        self.assertEqual(ticket.state, 'resolved')
        self.assertTrue(ticket.resolved_date)
        ticket.action_close()
        self.assertEqual(ticket.state, 'closed')

    def test_customer_asset_and_job(self):
        from datetime import date, timedelta
        asset = self.env['vuma.customer.asset'].create({
            'partner_id': self.partner.id,
            'asset_type': 'fridge',
            'warranty_start': date.today() - timedelta(days=400),
            'warranty_end': date.today() - timedelta(days=30),
        })
        self.assertTrue(asset.warranty_expired)
        job = self.env['vuma.service.job'].create({
            'asset_id': asset.id,
            'job_type': 'repair',
            'labour_hours': 2.0,
            'hourly_rate': 350.0,
            'parts_cost': 500.0,
        })
        self.assertAlmostEqual(job.total_cost, 1200.0, places=2)
        job.action_schedule()
        job.action_start()
        self.assertEqual(asset.state, 'in_repair')
        job.diagnosis = 'Compressor replaced'
        job.action_done()
        self.assertEqual(job.state, 'done')
        self.assertEqual(asset.state, 'active')
        asset.action_recover()
        self.assertEqual(asset.state, 'recovered')

    def test_rma_credit_note(self):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'invoice_date': '2026-06-01',
            'invoice_line_ids': [(0, 0, {
                'product_id': self.product.id,
                'quantity': 2.0,
                'price_unit': 500.0,
                'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        rma = self.env['vuma.rma'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'invoice_id': invoice.id,
            'reason': 'damaged',
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'quantity': 1.0,
                'disposition': 'scrap',
                'credit_amount': 500.0,
            })],
        })
        rma.action_submit()
        rma.action_approve()
        rma.action_receive()
        rma.action_inspect()
        self.assertEqual(rma.state, 'inspected')
        rma.action_create_credit_note()
        self.assertEqual(rma.state, 'credited')
        self.assertTrue(rma.credit_note_id)
        self.assertEqual(rma.credit_note_id.state, 'posted')
        self.assertEqual(rma.credit_note_id.move_type, 'out_refund')
