# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_finance_ops')
class TestFinanceOps(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.Account = self.env['account.account']
        self.expense = self.Account.search([
            ('company_ids', 'in', self.company.id),
            ('account_type', '=', 'expense')], limit=1)
        self.income = self.Account.search([
            ('company_ids', 'in', self.company.id),
            ('account_type', '=', 'income')], limit=1)
        self.asset = self.Account.search([
            ('company_ids', 'in', self.company.id),
            ('account_type', '=', 'asset_current')], limit=1)
        if not self.asset:
            self.asset = self.Account.search([
                ('company_ids', 'in', self.company.id),
                ('account_type', 'like', 'asset')], limit=1)
        self.liability = self.Account.search([
            ('company_ids', 'in', self.company.id),
            ('account_type', '=', 'liability_current')], limit=1)
        if not self.liability:
            self.liability = self.Account.search([
                ('company_ids', 'in', self.company.id),
                ('account_type', 'like', 'liability')], limit=1)
        self.journal = self.env['account.journal'].search([
            ('company_id', '=', self.company.id),
            ('type', '=', 'general')], limit=1)

    def test_accrual_schedule_and_posting(self):
        accrual = self.env['vuma.accrual'].create({
            'company_id': self.company.id,
            'accrual_type': 'prepayment',
            'amount': 3000.0,
            'start_date': date(2026, 1, 1),
            'end_date': date(2026, 3, 31),
            'expense_account_id': self.expense.id,
            'balance_account_id': self.asset.id,
            'offset_account_id': self.liability.id,
            'journal_id': self.journal.id,
        })
        accrual.action_confirm()
        self.assertEqual(accrual.state, 'running')
        self.assertEqual(len(accrual.line_ids), 3)
        self.assertAlmostEqual(accrual.line_ids[0].amount, 1000.0, places=2)
        self.assertTrue(accrual.initial_move_id)
        accrual.action_post_all()
        self.assertEqual(accrual.state, 'closed')
        self.assertEqual(accrual.posted_amount, 3000.0)

    def test_intercompany_recharge(self):
        other = self.env['res.company'].search([
            ('id', '!=', self.company.id)], limit=1)
        if not other:
            self.skipTest('Need a second company')
        other_expense = self.Account.search([
            ('company_ids', 'in', other.id),
            ('account_type', '=', 'expense')], limit=1)
        other_income = self.Account.search([
            ('company_ids', 'in', other.id),
            ('account_type', '=', 'income')], limit=1)
        if not (other_expense and other_income and self.income):
            self.skipTest('Companies lack chart of accounts')
        recharge = self.env['vuma.intercompany.recharge'].create({
            'from_company_id': self.company.id,
            'to_company_id': other.id,
            'description': 'Management fee',
            'amount': 5000.0,
            'income_account_id': self.income.id,
            'expense_account_id': other_expense.id,
        })
        recharge.action_post()
        self.assertEqual(recharge.state, 'posted')
        self.assertEqual(recharge.invoice_id.state, 'posted')
        self.assertEqual(recharge.bill_id.state, 'posted')
        self.assertEqual(recharge.invoice_id.amount_total, 5000.0)

    def test_consolidation_wizard(self):
        wizard = self.env['vuma.consolidation.wizard'].create({
            'company_ids': [(6, 0, self.company.ids)],
            'date_from': date(2025, 1, 1),
            'date_to': date(2026, 12, 31),
        })
        wizard.action_compute()
        self.assertTrue(wizard.line_ids)

    def test_close_checklist(self):
        period = self.env['vuma.close.period'].create({
            'name': 'Mar 2026 Close',
            'company_id': self.company.id,
            'date_from': date(2026, 3, 1),
            'date_to': date(2026, 3, 31),
        })
        period.action_start()
        self.assertTrue(period.line_ids)
        self.assertRaises(Exception, period.action_close)
        period.line_ids.filtered('blocker').write({'done': True})
        period.action_close()
        self.assertEqual(period.state, 'closed')

    def test_fixed_asset_impairment(self):
        asset = self.env['vuma.fixed.asset'].create({
            'name': 'Test Fridge',
            'company_id': self.company.id,
            'purchase_date': date(2026, 1, 1),
            'cost': 12000.0,
            'useful_life_months': 12,
            'journal_id': self.journal.id,
            'asset_account_id': self.asset.id,
            'accumulated_account_id': self.asset.id,
            'expense_account_id': self.expense.id,
            'impairment_account_id': self.expense.id,
            'tax_wear_tear_rate': 33.33,
        })
        asset.action_activate()
        self.assertGreater(asset.annual_tax_allowance, 0.0)
        asset.impairment_amount = 1500.0
        asset.action_record_impairment()
        self.assertAlmostEqual(asset.book_value, 10500.0, places=2)

    def test_payment_plan_and_treasury(self):
        partner = self.env['res.partner'].create({'name': 'Plan Customer'})
        product = self.env['product.product'].create({
            'name': 'Plan Product', 'type': 'service',
            'list_price': 300.0, 'taxes_id': [(6, 0, [])],
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'company_id': self.company.id,
            'invoice_date': date(2026, 1, 1),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id, 'quantity': 1.0,
                'price_unit': 300.0, 'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        plan = self.env['vuma.payment.plan'].create({
            'partner_id': partner.id,
            'company_id': self.company.id,
            'invoice_ids': [(6, 0, invoice.ids)],
            'instalment_count': 3,
            'start_date': date(2026, 2, 1),
        })
        plan.action_generate_schedule()
        self.assertEqual(plan.state, 'active')
        self.assertEqual(len(plan.line_ids), 3)
        self.assertAlmostEqual(sum(plan.line_ids.mapped('amount')), 300.0, places=2)
        facility = self.env['vuma.treasury.facility'].create({
            'name': 'Overdraft', 'company_id': self.company.id,
            'limit_amount': 100000.0, 'drawn_amount': 40000.0,
        })
        self.assertAlmostEqual(facility.available_amount, 60000.0, places=2)

    def test_dunning_automation(self):
        partner = self.env['res.partner'].create({'name': 'Overdue Customer'})
        product = self.env['product.product'].create({
            'name': 'Overdue Product', 'type': 'service',
            'list_price': 100.0, 'taxes_id': [(6, 0, [])],
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'company_id': self.company.id,
            'invoice_date': fields.Date.today() - timedelta(days=40),
            'invoice_date_due': fields.Date.today() - timedelta(days=12),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id, 'quantity': 1.0,
                'price_unit': 100.0, 'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        rule = self.env['vuma.dunning.rule'].create({
            'name': 'Reminder 1-30 days',
            'company_id': self.company.id,
            'days_overdue_min': 1,
            'days_overdue_max': 30,
            'letter_type': 'reminder',
        })
        letters = rule.action_generate_letters()
        self.assertEqual(len(letters), 1)
        self.assertEqual(letters.partner_id, partner)
        # Cooldown prevents a duplicate the next day.
        self.assertFalse(rule.action_generate_letters())

    def test_bank_rule_matching(self):
        partner = self.env['res.partner'].create({'name': 'Bank Customer'})
        bank_journal = self.env['account.journal'].search([
            ('company_id', '=', self.company.id),
            ('type', '=', 'bank')], limit=1)
        if not bank_journal:
            self.skipTest('No bank journal')
        rule = self.env['vuma.bank.rule'].create({
            'name': 'Bank fee rule',
            'company_id': self.company.id,
            'journal_id': bank_journal.id,
            'direction': 'out',
            'match_text': 'BANK CHARGE',
            'counterpart_account_id': self.expense.id,
        })
        line = self.env['account.bank.statement.line'].with_context(
            vuma_bank_rule_apply=True).create({
                'journal_id': bank_journal.id,
                'date': fields.Date.today(),
                'payment_ref': 'Monthly BANK CHARGE',
                'amount': -100.0,
            })
        self.assertEqual(line.vuma_bank_rule_id, rule)
        self.assertEqual(line.partner_id, partner.browse())
