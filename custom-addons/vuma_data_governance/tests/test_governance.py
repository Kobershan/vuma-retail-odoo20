# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_data_governance')
class TestDataGovernance(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.country_id = self.env.ref('base.za')
        self.category = self.env['vuma.data.category'].search(
            [('code', '=', 'personal_data')], limit=1)
        if not self.category:
            self.category = self.env['vuma.data.category'].create({
                'name': 'Personal Information', 'code': 'personal_data',
                'category_type': 'personal'})
        self.regime = self.env['vuma.data.regime'].search(
            [('code', '=', 'ZA_POPIA')], limit=1)
        if not self.regime:
            self.regime = self.env['vuma.data.regime'].create({
                'name': 'POPIA', 'code': 'ZA_POPIA',
                'country_id': self.env.ref('base.za').id,
                'sector': 'baseline', 'is_baseline': True})
        self.profile = self.env['vuma.company.compliance.profile'].create({
            'name': 'Test Profile',
            'company_id': self.company.id,
            'jurisdiction_id': self.env.ref('base.za').id,
            'sector': 'retail',
            'regime_ids': [(6, 0, self.regime.ids)],
        })

    def _rule(self, **vals):
        base = {
            'name': 'Test storage rule',
            'regime_id': self.regime.id,
            'data_category_id': self.category.id,
            'retention_days': 1825,
            'action': 'delete',
            'target_model': 'res.partner',
            'date_field': 'create_date',
            'encryption_level': 'at_rest',
            'access_level': 'restricted',
            'residency_region': 'ZA',
        }
        base.update(vals)
        rule = self.env['vuma.storage.rule'].create(base)
        rule.action_approve()
        return rule

    def test_seed_data_loaded(self):
        self.assertTrue(self.env['vuma.data.regime'].search([('code', '=', 'ZA_HEALTH')]))
        self.assertTrue(self.env['vuma.data.category'].search([('code', '=', 'pharma_gxp')]))
        self.assertTrue(self.env['vuma.storage.rule'].search(
            [('name', 'ilike', 'Cardholder')]))

    def test_strictest_rule_resolution(self):
        mandatory = self._rule(name='Mandatory 5 years', retention_days=1825, mandatory=True)
        # Company override shorter than mandatory must not weaken the retained period.
        self._rule(name='Company 1 year', retention_days=365, company_id=self.company.id)
        resolved = self.env['vuma.storage.rule']._vuma_resolve(
            self.company, category=self.category, model_name='res.partner')
        self.assertTrue(resolved)
        self.assertEqual(resolved['retention_days'], 1825)
        self.assertIn(mandatory.id, resolved['rule_ids'])

    def test_early_disposal_block_and_hold(self):
        self._rule(retention_days=3650)
        partner = self.env['res.partner'].create({'name': 'Governance Customer'})
        with self.assertRaises(Exception):
            partner.unlink()
        # Override context allows technical cleanup.
        partner.with_context(vuma_retention_override=True).unlink()

    def test_retention_scan_hold_and_disposal(self):
        partner = self.env['res.partner'].create({'name': 'Disposable Customer'})
        # Zero-day retention rule makes the partner immediately eligible.
        rule = self._rule(
            name='Zero day rule', retention_days=0, action='delete',
            target_model='res.partner', date_field='create_date')
        hold = self.env['vuma.legal.hold'].create({
            'name': 'Litigation hold',
            'company_id': self.company.id,
            'scope': 'record',
            'record_model': 'res.partner',
            'record_id': partner.id,
            'reason': 'Litigation',
        })
        run = self.env['vuma.retention.run'].create({'company_id': self.company.id})
        run.action_scan()
        target_lines = run.line_ids.filtered(
            lambda l: l.record_model == 'res.partner' and l.record_id == partner.id)
        line = target_lines
        self.assertTrue(line)
        self.assertEqual(line.state, 'blocked_by_hold')
        hold.action_release()
        run.action_scan()
        target_lines = run.line_ids.filtered(
            lambda l: l.record_model == 'res.partner' and l.record_id == partner.id)
        line = target_lines
        self.assertEqual(line.state, 'candidate')
        # Keep the test to the partner created here; other historical records
        # are left untouched in this scan.
        (run.line_ids - target_lines).write({'state': 'skipped'})
        run.action_approve()
        run.action_execute()
        line = run.line_ids.filtered(
            lambda l: l.record_model == 'res.partner' and l.record_id == partner.id)
        self.assertEqual(line.state, 'disposed')
        self.assertFalse(self.env['res.partner'].search([('id', '=', partner.id)]))
        self.assertTrue(run.export_file)
        self.assertEqual(rule.state, 'approved')

    def test_storage_control_audit(self):
        self._rule(name='Encryption rule', encryption_level='at_rest',
                   residency_region='ZA', immutable=True)
        self.company.write({
            'vuma_encryption_at_rest': 'none',
            'vuma_storage_region': 'EU',
            'vuma_backup_immutable': False,
        })
        audit = self.env['vuma.storage.audit'].create({'company_id': self.company.id})
        audit.action_scan()
        self.assertGreater(audit.gap_count, 0)
        self.company.write({
            'vuma_encryption_at_rest': 'at_rest',
            'vuma_storage_region': 'ZA',
            'vuma_backup_immutable': True,
            'vuma_backup_retention_days': 30,
        })
        audit.action_scan()
        self.assertEqual(audit.gap_count, 0)
