# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_workforce')
class TestWorkforce(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.currency = self.company.currency_id
        self.employee = self.env['hr.employee'].create({
            'name': 'Test Driver',
            'company_id': self.company.id,
        })
        self.contract = self.env['vuma.employment.contract'].create({
            'employee_id': self.employee.id,
            'company_id': self.company.id,
            'basic_wage': 20000.0,
            'housing_allowance': 2000.0,
            'start_date': date(2026, 1, 1),
        })

    def test_contract_activation(self):
        self.contract.action_activate()
        self.assertEqual(self.contract.state, 'active')
        self.assertEqual(self.contract.total_allowances, 2000.0)

    def test_payroll_calculation_and_posting(self):
        self.contract.action_activate()
        period = self.env['vuma.payroll.period'].create({
            'company_id': self.company.id,
            'date_from': date(2026, 3, 1),
            'date_to': date(2026, 3, 31),
        })
        period.action_calculate()
        self.assertEqual(period.state, 'calculated')
        self.assertEqual(len(period.payslip_ids), 1)
        slip = period.payslip_ids
        self.assertAlmostEqual(slip.gross_wage, 22000.0, places=2)
        # UIF is capped at R177.12 per month.
        self.assertAlmostEqual(slip.uif_employee, 177.12, places=2)
        self.assertAlmostEqual(slip.uif_employer, 177.12, places=2)
        self.assertGreater(slip.paye, 0.0)
        self.assertAlmostEqual(
            slip.net_wage, slip.gross_wage - slip.paye - slip.uif_employee, places=2)
        period.action_review()
        self.assertEqual(period.state, 'reviewed')

    def test_payroll_exemptions(self):
        self.contract.write({'paye_exempt': True, 'uif_exempt': True, 'sdl_exempt': True})
        self.contract.action_activate()
        period = self.env['vuma.payroll.period'].create({
            'date_from': date(2026, 4, 1),
            'date_to': date(2026, 4, 30),
        })
        period.action_calculate()
        slip = period.payslip_ids
        self.assertEqual(slip.paye, 0.0)
        self.assertEqual(slip.uif_employee, 0.0)
        self.assertEqual(slip.sdl, 0.0)
        self.assertAlmostEqual(slip.net_wage, slip.gross_wage, places=2)

    def test_commission_generation(self):
        partner = self.env['res.partner'].create({'name': 'Commission Customer'})
        product = self.env['product.product'].create({
            'name': 'Commission Product', 'type': 'service',
            'list_price': 1000.0, 'taxes_id': [(6, 0, [])],
        })
        rule = self.env['vuma.commission.rule'].create({
            'name': 'Rep 10%',
            'company_id': self.company.id,
            'user_id': self.env.user.id,
            'rate_percent': 10.0,
            'date_from': date(2026, 5, 1),
            'date_to': date(2026, 5, 31),
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'company_id': self.company.id,
            'invoice_date': date(2026, 5, 15),
            'invoice_date_due': date(2026, 5, 15),
            'invoice_user_id': self.env.user.id,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'quantity': 2.0,
                'price_unit': 1000.0,
                'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        rule.action_generate()
        self.assertEqual(len(rule.line_ids), 1)
        self.assertAlmostEqual(rule.line_ids.base_amount, 2000.0, places=2)
        self.assertAlmostEqual(rule.line_ids.amount, 200.0, places=2)
        rule.action_approve()
        self.assertEqual(rule.line_ids.state, 'approved')

    def test_employee_record(self):
        record = self.env['vuma.employee.record'].create({
            'name': 'Onboarding induction',
            'employee_id': self.employee.id,
            'record_type': 'onboarding',
            'summary': 'Induction completed',
        })
        record.action_open()
        self.assertEqual(record.state, 'open')
        record.action_close()
        self.assertEqual(record.state, 'closed')

    def test_compliance_and_training_cron(self):
        log = self.env['vuma.employee.compliance'].create({
            'name': 'PDP',
            'employee_id': self.employee.id,
            'doc_type': 'pdp',
            'expiry_date': date.today() + timedelta(days=5),
        })
        self.assertIn(log.state, ('expiring', 'expired'))
        training = self.env['vuma.training.record'].create({
            'name': 'Forklift',
            'employee_id': self.employee.id,
            'date': date.today() - timedelta(days=30),
            'expiry_date': date.today() - timedelta(days=1),
        })
        self.env['vuma.employee.compliance']._cron_compliance_alerts()
        self.assertTrue(log.last_alert_date)
        self.env['vuma.training.record']._cron_training_expiry()
        self.assertEqual(training.state, 'expired')
