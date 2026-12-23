# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_commercial_ops')
class TestCommercialOps(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.partner = self.env['res.partner'].create({
            'name': 'Commercial Customer', 'customer_rank': 1,
        })
        self.product = self.env['product.product'].create({
            'name': 'Commercial Product', 'type': 'consu',
            'list_price': 1000.0, 'taxes_id': [(6, 0, [])],
        })

    def _invoice(self, partner, qty=1.0, price=1000.0, date_value=date(2026, 5, 15)):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'company_id': self.company.id,
            'invoice_date': date_value,
            'invoice_line_ids': [(0, 0, {
                'product_id': self.product.id,
                'quantity': qty,
                'price_unit': price,
                'tax_ids': [(6, 0, [])],
            })],
        })
        move.action_post()
        return move

    def test_customer_rebate_agreement(self):
        self._invoice(self.partner, qty=5.0, price=1000.0)
        agreement = self.env['vuma.customer.agreement'].create({
            'name': 'Volume 2%',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'agreement_type': 'volume_rebate',
            'date_from': date(2026, 5, 1),
            'date_to': date(2026, 6, 30),
            'target_amount': 4000.0,
            'rebate_percent': 2.0,
        })
        agreement.action_activate()
        agreement.action_compute_claim()
        claim = agreement.claim_ids
        self.assertEqual(len(claim), 1)
        self.assertAlmostEqual(claim.sales_base, 5000.0, places=2)
        self.assertAlmostEqual(claim.rebate_amount, 100.0, places=2)
        claim.action_approve()
        claim.action_create_credit_note()
        self.assertEqual(claim.state, 'credited')
        self.assertEqual(claim.credit_note_id.state, 'posted')
        self.assertEqual(claim.credit_note_id.amount_total, 100.0)

    def test_customer_segmentation_fields(self):
        self.partner.write({
            'vuma_segment': 'key_account',
            'vuma_marketing_opt_in': True,
        })
        self.assertEqual(self.partner.vuma_segment, 'key_account')
        self.assertTrue(self.partner.vuma_marketing_opt_in)

    def test_marketing_campaign_roi(self):
        campaign = self.env['vuma.marketing.campaign'].create({
            'name': 'Winter Promo',
            'company_id': self.company.id,
            'channel': 'email',
            'date_from': date(2026, 6, 1),
            'date_to': date(2026, 6, 30),
            'budget': 1000.0,
            'actual_cost': 500.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'vuma_is_mixed_basket': False,
            'vuma_campaign_id': campaign.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 3.0,
                'price_unit': 1000.0,
                'company_id': self.company.id,
                'vuma_source_company_id': self.company.id,
            })],
        })
        sale_order.action_confirm()
        campaign.invalidate_recordset()
        self.assertEqual(campaign.order_count, 1)
        self.assertAlmostEqual(campaign.actual_revenue, 3000.0, places=2)
        self.assertAlmostEqual(campaign.roi_percent, 500.0, places=2)
