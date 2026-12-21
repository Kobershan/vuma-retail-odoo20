# -*- coding: utf-8 -*-
"""Creditor profile, supplier rebates/discounts and reconciliation report."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class VumaCreditorTest(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.product = cls.env['product.product'].create({
            'name': 'Creditor Test Service',
            'type': 'service',
            'purchase_ok': True,
            'list_price': 100.0,
            'standard_price': 80.0,
            'supplier_taxes_id': [Command.clear()],
            'taxes_id': [Command.clear()],
        })
        cls.supplier = cls.env['res.partner'].create({
            'name': 'Creditor Test Direct Supplier',
            'supplier_rank': 1,
        })
        cls.buying_supplier = cls.env['res.partner'].create({
            'name': 'Creditor Test Buying Group Supplier',
            'supplier_rank': 1,
            'vuma_supplier_type': 'buying_group',
            'vuma_buying_group_name': 'Test Buying Group',
        })
        cls.journal = cls.env['account.journal'].search([
            ('company_id', '=', cls.company.id),
            ('type', 'in', ('bank', 'cash')),
        ], order='type desc, id', limit=1)

    def _make_bill(self, partner=None, amount=1000.0, due_days=10,
                   invoice_days_ago=0):
        today = fields.Date.context_today(self)
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': (partner or self.supplier).id,
            'company_id': self.company.id,
            'invoice_date': today - timedelta(days=invoice_days_ago),
            'invoice_date_due': today + timedelta(days=due_days),
            'invoice_line_ids': [Command.create({
                'product_id': self.product.id,
                'name': self.product.name,
                'quantity': 1.0,
                'price_unit': amount,
                'tax_ids': [Command.clear()],
            })],
        })
        bill.action_post()
        return bill

    def _wizard(self, partner, **vals):
        today = fields.Date.context_today(self)
        values = {
            'partner_id': partner.id,
            'company_ids': [Command.set([self.company.id])],
            'date_from': today - timedelta(days=90),
            'date_to': today,
        }
        values.update(vals)
        return self.env['vuma.creditor.reconciliation.wizard'].create(values)

    # --------------------------------------------------------- profile
    def test_supplier_is_not_a_customer_and_has_creditor_profile(self):
        self.assertTrue(self.supplier.vuma_is_supplier)
        self.assertFalse(self.supplier.vuma_is_customer)
        customer = self.env['res.partner'].create({
            'name': 'Creditor Test Customer',
            'customer_rank': 1,
            'email': 'creditor.customer@test.example',
        })
        self.assertTrue(customer.vuma_is_customer)
        self.assertFalse(customer.vuma_is_supplier)

        self.supplier.write({
            'vuma_supplier_credit_limit': 25000.0,
            'vuma_supplier_credit_terms_note': '30 days from statement',
        })
        self.assertEqual(self.supplier.vuma_supplier_credit_limit, 25000.0)
        # The supplier credit limit is ours with them, not a customer limit.
        self.assertEqual(self.supplier.credit_limit, 0.0)
        self.assertEqual(self.supplier.vuma_supplier_type, 'direct')
        self.assertEqual(self.buying_supplier.vuma_supplier_type, 'buying_group')

    def test_combined_partner_form_has_creditor_tab(self):
        arch = etree_to_string(
            self.env.ref('base.view_partner_form')._get_combined_arch())
        self.assertIn('name="vuma_supplier"', arch)
        self.assertIn('vuma_supplier_credit_limit', arch)
        self.assertIn('vuma_supplier_discount_ids', arch)
        self.assertIn('vuma_supplier_type', arch)

    # --------------------------------------------------------- discounts
    def test_discount_option_type_defaults_and_validation(self):
        settlement = self.env['vuma.supplier.discount.option'].create({
            'name': 'Settlement 2.5%',
            'partner_id': self.supplier.id,
            'discount_type': 'settlement',
            'rate_percent': 2.5,
        })
        trade = self.env['vuma.supplier.discount.option'].create({
            'name': 'Trade 5%',
            'partner_id': self.supplier.id,
            'discount_type': 'trade',
            'rate_percent': 5.0,
        })
        allowance = self.env['vuma.supplier.discount.option'].create({
            'name': 'Distribution 3%',
            'partner_id': self.supplier.id,
            'discount_type': 'distribution',
            'rate_percent': 3.0,
        })
        self.assertTrue(settlement.revoke_if_late)
        self.assertFalse(trade.revoke_if_late)
        self.assertFalse(allowance.revoke_if_late)
        self.assertEqual(settlement.applies_to, 'outstanding')
        with self.assertRaises(ValidationError):
            settlement.rate_percent = 101.0
        with self.assertRaises(ValidationError):
            trade.write({
                'date_start': fields.Date.context_today(self),
                'date_end': fields.Date.context_today(self) - timedelta(days=1),
            })
        with self.assertRaises(ValidationError):
            self.env['vuma.supplier.discount.option'].create({
                'name': 'Bad dates',
                'partner_id': self.supplier.id,
                'date_start': fields.Date.context_today(self),
                'date_end': fields.Date.context_today(self) - timedelta(days=1),
            })

    def test_company_late_payment_policy_overrides_option(self):
        settlement = self.env['vuma.supplier.discount.option'].create({
            'name': 'Settlement',
            'partner_id': self.supplier.id,
            'discount_type': 'settlement',
            'rate_percent': 10.0,
        })
        revoke, _label = settlement._vuma_effective_revoke()
        self.assertTrue(revoke)
        self.company.vuma_supplier_late_discount_policy = 'honour_all'
        try:
            revoke, label = settlement._vuma_effective_revoke()
            self.assertFalse(revoke)
            self.assertIn('honour', label.lower())
        finally:
            self.company.vuma_supplier_late_discount_policy = 'option'
        trade = self.env['vuma.supplier.discount.option'].create({
            'name': 'Trade',
            'partner_id': self.supplier.id,
            'discount_type': 'trade',
            'rate_percent': 5.0,
        })
        self.company.vuma_supplier_late_discount_policy = 'revoke_all'
        try:
            revoke, label = trade._vuma_effective_revoke()
            self.assertTrue(revoke)
            self.assertIn('revoke', label.lower())
        finally:
            self.company.vuma_supplier_late_discount_policy = 'option'

    # ------------------------------------------------- reconciliation
    def test_reconciliation_totals_with_and_without_discounts(self):
        bill = self._make_bill(amount=1000.0, due_days=10)
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Settlement 10%',
            'partner_id': self.supplier.id,
            'discount_type': 'settlement',
            'rate_percent': 10.0,
        })
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Trade 5%',
            'partner_id': self.supplier.id,
            'discount_type': 'trade',
            'rate_percent': 5.0,
        })
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Distribution 2%',
            'partner_id': self.supplier.id,
            'discount_type': 'distribution',
            'rate_percent': 2.0,
        })
        wizard = self._wizard(self.supplier)
        data = wizard._get_reconciliation_data()
        self.assertEqual(len(data['invoices']), 1)
        self.assertEqual(data['invoices'][0]['name'], bill.name)
        self.assertAlmostEqual(data['total_without_discount'], 1000.0)
        self.assertAlmostEqual(data['total_discounts'], 170.0)
        self.assertAlmostEqual(data['total_revoked_discounts'], 0.0)
        self.assertAlmostEqual(data['total_with_discounts'], 830.0)
        self.assertAlmostEqual(data['total_outstanding'], 1000.0)

        html, _type = self.env['ir.actions.report']._render_qweb_html(
            'vuma_retail_ops.action_report_creditor_reconciliation',
            wizard.ids)
        html = html.decode()
        self.assertIn(self.supplier.name, html)
        self.assertIn('Total amount to pay considering discounts', html)

    def test_overdue_settlement_discount_is_revoked_but_trade_is_honoured(self):
        self._make_bill(amount=1000.0, due_days=-5, invoice_days_ago=20)
        settlement = self.env['vuma.supplier.discount.option'].create({
            'name': 'Settlement 10%',
            'partner_id': self.supplier.id,
            'discount_type': 'settlement',
            'rate_percent': 10.0,
        })
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Trade 5%',
            'partner_id': self.supplier.id,
            'discount_type': 'trade',
            'rate_percent': 5.0,
        })
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Distribution 2%',
            'partner_id': self.supplier.id,
            'discount_type': 'distribution',
            'rate_percent': 2.0,
        })
        wizard = self._wizard(self.supplier)
        data = wizard._get_reconciliation_data()
        self.assertAlmostEqual(data['total_without_discount'], 1000.0)
        self.assertAlmostEqual(data['total_discounts'], 70.0)
        self.assertAlmostEqual(data['total_revoked_discounts'], 100.0)
        self.assertAlmostEqual(data['total_with_discounts'], 930.0)
        settlement_line = [d for d in data['discounts'] if d['name'] == 'Settlement 10%'][0]
        self.assertAlmostEqual(settlement_line['discount_amount'], 0.0)
        self.assertAlmostEqual(settlement_line['revoked_amount'], 100.0)
        self.assertIn('Revoked', settlement_line['status'])
        self.assertTrue(data['invoices'][0]['is_overdue'])

        # Company policy can override the option.
        self.company.vuma_supplier_late_discount_policy = 'honour_all'
        try:
            honoured = wizard._get_reconciliation_data()
            self.assertAlmostEqual(honoured['total_discounts'], 170.0)
            self.assertAlmostEqual(honoured['total_revoked_discounts'], 0.0)
            self.assertAlmostEqual(honoured['total_with_discounts'], 830.0)
        finally:
            self.company.vuma_supplier_late_discount_policy = 'option'

    def test_reconciliation_shows_payments_and_partial_balance(self):
        if not self.journal:
            self.skipTest('No bank or cash journal configured')
        bill = self._make_bill(amount=1000.0, due_days=10)
        today = fields.Date.context_today(self)
        register = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=bill.ids,
        ).create({
            'payment_date': today,
            'journal_id': self.journal.id,
            'amount': 400.0,
            'group_payment': True,
            'custom_user_amount': 400.0,
        })
        register._create_payments()

        wizard = self._wizard(self.supplier)
        data = wizard._get_reconciliation_data()
        self.assertEqual(len(data['payments']), 1)
        self.assertAlmostEqual(data['total_payments'], 400.0)
        self.assertEqual(len(data['invoices']), 1)
        self.assertAlmostEqual(data['invoices'][0]['outstanding'], 600.0)
        self.assertAlmostEqual(data['invoices'][0]['paid'], 400.0)
        self.assertAlmostEqual(data['total_without_discount'], 600.0)

    # ------------------------------------------- buying group membership
    def test_discount_source_and_negotiation_defaults_follow_supplier_type(self):
        direct_option = self.env['vuma.supplier.discount.option'].create({
            'name': 'Direct Trade 5%',
            'partner_id': self.supplier.id,
            'discount_type': 'trade',
            'rate_percent': 5.0,
            'negotiated_with': 'Owner / national buyer',
        })
        group_option = self.env['vuma.supplier.discount.option'].create({
            'name': 'Group Rebate 7%',
            'partner_id': self.buying_supplier.id,
            'discount_type': 'volume',
            'rate_percent': 7.0,
            'date_start': fields.Date.context_today(self),
        })
        self.assertEqual(direct_option.source, 'direct_supplier')
        self.assertEqual(direct_option.negotiation_level, 'salesperson')
        self.assertEqual(group_option.source, 'buying_group')
        self.assertEqual(group_option.negotiation_level, 'buying_group')

        direct_option.rate_percent = 6.0
        self.assertEqual(direct_option.rate_percent, 6.0)
        self.assertTrue(direct_option.message_ids)

    def test_buying_group_monthly_rate_versions_apply_to_their_period(self):
        today = fields.Date.context_today(self)
        self._make_bill(
            partner=self.buying_supplier, amount=1000.0,
            invoice_days_ago=45, due_days=30)
        self._make_bill(
            partner=self.buying_supplier, amount=1000.0,
            invoice_days_ago=10, due_days=30)
        month_start = today.replace(day=1)
        previous_month_end = month_start - timedelta(days=1)
        previous_month_start = previous_month_end.replace(day=1)
        old_option = self.env['vuma.supplier.discount.option'].create({
            'name': 'Group Rebate previous month',
            'partner_id': self.buying_supplier.id,
            'discount_type': 'volume',
            'applies_to': 'purchases',
            'rate_percent': 10.0,
            'date_start': previous_month_start,
            'date_end': previous_month_end,
        })
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Group Rebate current month',
            'partner_id': self.buying_supplier.id,
            'discount_type': 'volume',
            'applies_to': 'purchases',
            'rate_percent': 5.0,
            'date_start': month_start,
            'date_end': today + timedelta(days=30),
        })
        self.assertEqual(old_option.source, 'buying_group')
        # The previous month's bill is 1000 * 10%; this month's is 1000 * 5%.
        # Use an as-at date after both bills.
        wizard = self._wizard(
            self.buying_supplier,
            date_from=previous_month_start,
            date_to=today,
        )
        data = wizard._get_reconciliation_data()
        self.assertAlmostEqual(data['total_without_discount'], 2000.0)
        self.assertAlmostEqual(data['total_discounts'], 150.0)
        self.assertAlmostEqual(data['total_with_discounts'], 1850.0)
        old_line = [
            d for d in data['discounts']
            if d['name'] == 'Group Rebate previous month'][0]
        new_line = [
            d for d in data['discounts']
            if d['name'] == 'Group Rebate current month'][0]
        self.assertAlmostEqual(old_line['discount_amount'], 100.0)
        self.assertAlmostEqual(new_line['discount_amount'], 50.0)

    def test_removal_from_buying_group_ends_its_discounts(self):
        self._make_bill(partner=self.buying_supplier, amount=1000.0)
        group_option = self.env['vuma.supplier.discount.option'].create({
            'name': 'Group Rebate 10%',
            'partner_id': self.buying_supplier.id,
            'discount_type': 'volume',
            'rate_percent': 10.0,
        })
        direct_option = self.env['vuma.supplier.discount.option'].create({
            'name': 'Direct Agreed 2%',
            'partner_id': self.buying_supplier.id,
            'source': 'direct_supplier',
            'negotiation_level': 'senior',
            'discount_type': 'trade',
            'rate_percent': 2.0,
        })
        self.buying_supplier.action_vuma_remove_from_buying_group()
        today = fields.Date.context_today(self)
        self.assertEqual(
            self.buying_supplier.vuma_buying_group_removed_date, today)
        self.assertEqual(group_option.date_end, today)

        # On the removal date the option still applies; after it, the
        # buying-group discount falls away while the direct agreement stays.
        wizard = self._wizard(
            self.buying_supplier,
            date_from=today - timedelta(days=30),
            date_to=today + timedelta(days=1),
        )
        data = wizard._get_reconciliation_data()
        self.assertAlmostEqual(data['total_without_discount'], 1000.0)
        self.assertAlmostEqual(data['total_discounts'], 20.0)
        self.assertAlmostEqual(data['total_with_discounts'], 980.0)
        self.assertAlmostEqual(data['total_fallen_away_discounts'], 100.0)
        group_line = [
            d for d in data['discounts']
            if d['name'] == 'Group Rebate 10%'][0]
        self.assertAlmostEqual(group_line['discount_amount'], 0.0)
        self.assertAlmostEqual(group_line['fallen_away_amount'], 100.0)
        self.assertIn('removed from buying group', group_line['status'])
        direct_line = [
            d for d in data['discounts']
            if d['name'] == 'Direct Agreed 2%'][0]
        self.assertAlmostEqual(direct_line['discount_amount'], 20.0)
        self.assertTrue(direct_option.active)

    def test_purchase_report_splits_a_removed_supplier_by_invoice_date(self):
        today = fields.Date.context_today(self)
        removed_date = today - timedelta(days=5)
        self.buying_supplier.vuma_buying_group_removed_date = removed_date
        self.buying_supplier.vuma_buying_group_removal_reason = (
            'Disagreed on monthly rebate terms and removed from list')
        # Before removal: buying group purchase. After removal: direct.
        self._make_bill(
            partner=self.buying_supplier, amount=1000.0,
            invoice_days_ago=10, due_days=30)
        self._make_bill(
            partner=self.buying_supplier, amount=600.0,
            invoice_days_ago=1, due_days=30)
        wizard = self.env['vuma.supplier.purchase.wizard'].create({
            'date_from': today - timedelta(days=60),
            'date_to': today,
            'company_ids': [Command.set([self.company.id])],
        })
        data = wizard._get_report_data()
        self.assertEqual(len(data['buying_group_lines']), 1)
        self.assertEqual(len(data['direct_lines']), 1)
        self.assertAlmostEqual(
            data['buying_group_lines'][0]['purchases_untaxed'], 1000.0)
        self.assertAlmostEqual(
            data['direct_lines'][0]['purchases_untaxed'], 600.0)
        self.assertIn(
            'left buying group',
            data['direct_lines'][0]['supplier_type_label'])

    # ------------------------------------------------- purchase report
    def test_purchase_report_separates_direct_and_buying_group(self):
        today = fields.Date.context_today(self)
        self._make_bill(partner=self.supplier, amount=1000.0,
                        due_days=10)
        self._make_bill(partner=self.buying_supplier, amount=2000.0,
                        due_days=10)
        self.env['vuma.supplier.discount.option'].create({
            'name': 'Settlement 5%',
            'partner_id': self.supplier.id,
            'discount_type': 'settlement',
            'rate_percent': 5.0,
        })
        agreement = self.env['vuma.rebate.agreement'].create({
            'name': 'Direct Volume Rebate',
            'partner_id': self.supplier.id,
            'company_id': self.company.id,
            'rebate_type': 'volume',
            'rate_percent': 5.0,
            'date_start': today - timedelta(days=30),
            'date_end': today + timedelta(days=30),
        })
        self.env['vuma.rebate.accrual'].create({
            'agreement_id': agreement.id,
            'period_start': today.replace(day=1),
            'period_end': today,
            'basis_amount': 1000.0,
            'amount': 50.0,
        })
        self.env['vuma.rebate.claim'].create({
            'agreement_id': agreement.id,
            'date_start': today.replace(day=1),
            'date_end': today,
            'basis_amount': 1000.0,
            'claimed_amount': 50.0,
            'approved_amount': 50.0,
            'state': 'settled',
        })

        wizard = self.env['vuma.supplier.purchase.wizard'].create({
            'date_from': today - timedelta(days=90),
            'date_to': today,
            'company_ids': [Command.set([self.company.id])],
        })
        data = wizard._get_report_data()
        self.assertEqual(len(data['direct_lines']), 1)
        self.assertEqual(len(data['buying_group_lines']), 1)
        direct = data['direct_lines'][0]
        buying = data['buying_group_lines'][0]
        self.assertEqual(direct['partner_id'], self.supplier.id)
        self.assertAlmostEqual(direct['purchases_untaxed'], 1000.0)
        self.assertIn('Settlement 5%', direct['discount_summary'])
        self.assertAlmostEqual(direct['rebate_accrued'], 50.0)
        self.assertAlmostEqual(direct['rebate_claimed'], 50.0)
        self.assertAlmostEqual(direct['rebate_settled'], 50.0)
        self.assertEqual(buying['partner_id'], self.buying_supplier.id)
        self.assertEqual(buying['buying_group_name'], 'Test Buying Group')
        self.assertAlmostEqual(buying['purchases_untaxed'], 2000.0)
        self.assertAlmostEqual(data['totals']['direct']['purchases_untaxed'], 1000.0)
        self.assertAlmostEqual(data['totals']['buying_group']['purchases_untaxed'], 2000.0)
        self.assertAlmostEqual(data['totals']['all']['purchases_untaxed'], 3000.0)

        html, _type = self.env['ir.actions.report']._render_qweb_html(
            'vuma_retail_ops.action_report_supplier_purchases', wizard.ids)
        html = html.decode()
        self.assertIn('Direct Suppliers', html)
        self.assertIn('Buying Groups', html)
        self.assertIn(self.buying_supplier.name, html)

        group_wizard = self.env['vuma.supplier.purchase.wizard'].create({
            'date_from': today - timedelta(days=90),
            'date_to': today,
            'company_ids': [Command.set([self.company.id])],
            'supplier_type': 'buying_group',
        })
        group_data = group_wizard._get_report_data()
        self.assertEqual(len(group_data['direct_lines']), 0)
        self.assertEqual(len(group_data['buying_group_lines']), 1)


def etree_to_string(element):
    from lxml import etree
    return etree.tostring(element, encoding='unicode')
