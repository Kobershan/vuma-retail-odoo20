# -*- coding: utf-8 -*-
import base64
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, tagged


class _FakeResponse:
    def __init__(self, code=200, body=b'ok'):
        self._code = code
        self._body = body

    def getcode(self):
        return self._code

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@tagged('post_install', '-at_install', 'vuma_platform_ops')
class TestPlatformOps(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.partner = self.env['res.partner'].create({'name': 'Platform Partner'})

    def test_webhook_emission_and_send(self):
        endpoint = self.env['vuma.webhook.endpoint'].create({
            'name': 'Test hook',
            'company_id': self.company.id,
            'url': 'https://example.invalid/hook',
            'event': 'invoice.posted',
            'secret': 'secret123',
        })
        product = self.env['product.product'].create({
            'name': 'Webhook Product', 'type': 'service',
            'list_price': 100.0, 'taxes_id': [(6, 0, [])],
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id, 'quantity': 1.0,
                'price_unit': 100.0, 'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        deliveries = self.env['vuma.webhook.delivery'].search([
            ('endpoint_id', '=', endpoint.id)])
        self.assertEqual(len(deliveries), 1)
        with patch('urllib.request.urlopen', return_value=_FakeResponse()):
            deliveries.action_send()
        self.assertEqual(deliveries.state, 'sent')
        self.assertEqual(deliveries.response_code, 200)
        self.assertEqual(endpoint.last_status, 'sent')

    def test_webhook_failure_and_dead_letter(self):
        endpoint = self.env['vuma.webhook.endpoint'].create({
            'name': 'Failing hook', 'company_id': self.company.id,
            'url': 'https://example.invalid/fail', 'event': 'bill.posted',
        })
        delivery = self.env['vuma.webhook.delivery'].create({
            'endpoint_id': endpoint.id, 'event': 'bill.posted',
            'payload': '{"x": 1}', 'attempts': 4,
        })
        with patch('urllib.request.urlopen', side_effect=OSError('down')):
            delivery.action_send()
        self.assertEqual(delivery.state, 'dead')
        self.assertIn('down', delivery.last_error)

    def test_document_intake(self):
        intake = self.env['vuma.document.intake'].create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'document': base64.b64encode(b'fake pdf').decode('utf-8'),
            'document_name': 'INV-2026-03-15-1250.50.pdf',
        })
        intake.action_parse_metadata()
        self.assertEqual(intake.invoice_date, date(2026, 3, 15))
        self.assertAlmostEqual(intake.detected_amount, 1250.50, places=2)
        intake.action_create_bill()
        self.assertEqual(intake.state, 'processed')
        self.assertTrue(intake.invoice_id)
        self.assertEqual(intake.invoice_id.move_type, 'in_invoice')
        self.assertEqual(intake.invoice_id.state, 'draft')
        attachments = self.env['ir.attachment'].search([
            ('res_model', '=', 'account.move'), ('res_id', '=', intake.invoice_id.id)])
        self.assertTrue(attachments)

    def test_devices_and_push(self):
        device = self.env['vuma.mobile.device'].create({
            'device_id': 'ANDROID-001', 'name': 'Driver tablet',
            'user_id': self.env.user.id, 'platform': 'android',
        })
        notification = self.env['vuma.push.notification'].create({
            'device_id': device.id, 'title': 'New delivery',
        })
        notification.action_send()
        self.assertEqual(notification.state, 'failed')
        device.write({'push_token': 'token-abc'})
        self.env['ir.config_parameter'].sudo().set_str(
            'vuma_platform.push_url', 'https://example.invalid/push')
        notification2 = self.env['vuma.push.notification'].create({
            'device_id': device.id, 'title': 'New delivery',
        })
        with patch('urllib.request.urlopen', return_value=_FakeResponse()):
            notification2.action_send()
        self.assertEqual(notification2.state, 'sent')
        device.action_request_wipe()
        self.assertTrue(device.wipe_requested)

    def test_privacy_request_export_and_anonymise(self):
        request = self.env['vuma.privacy.request'].create({
            'company_id': self.company.id,
            'partner_id': self.partner.id,
            'request_type': 'access',
            'identity_verified': True,
        })
        self.assertEqual(request.due_date, fields.Date.today() + timedelta(days=30))
        request.action_start()
        request.action_complete()
        self.assertEqual(request.state, 'completed')
        self.assertTrue(request.export_file)
        deletion = self.env['vuma.privacy.request'].create({
            'partner_id': self.partner.id,
            'request_type': 'deletion',
            'identity_verified': True,
            'received_date': fields.Date.today() - timedelta(days=40),
        })
        deletion.action_anonymise()
        self.assertEqual(deletion.state, 'completed')
        self.assertTrue(self.partner.vuma_anonymised)
        self.assertIn('REDACTED', self.partner.name)

    def test_health_alert_and_security_audit(self):
        self.env['vuma.privacy.request'].create({
            'partner_id': self.partner.id,
            'request_type': 'access',
            'identity_verified': False,
            'received_date': fields.Date.today() - timedelta(days=40),
        })
        self.env['vuma.health.alert']._cron_health_check()
        alert = self.env['vuma.health.alert'].search([
            ('check_type', '=', 'privacy_overdue')], limit=1)
        self.assertTrue(alert)
        self.assertEqual(alert.state, 'open')
        alert.action_resolve()
        self.assertEqual(alert.state, 'resolved')

        wizard = self.env['vuma.security.audit'].create({
            'company_id': self.company.id})
        wizard.action_scan()
        self.assertTrue(wizard.line_ids)
        self.assertGreaterEqual(wizard.missing_mfa_count, 0)
        delegation = self.env['vuma.approval.delegation'].create({
            'name': 'Annual leave',
            'delegator_id': self.env.user.id,
            'delegate_id': self.env.ref('base.user_admin').id,
            'date_from': fields.Date.today(),
            'date_to': fields.Date.today() + timedelta(days=5),
        })
        delegation.action_activate()
        self.assertTrue(delegation.active_now)

    def test_data_quality_scan_and_merge(self):
        p2 = self.env['res.partner'].create({
            'name': 'Duplicate Partner',
            'email': 'dupe@example.com',
        })
        p3 = self.env['res.partner'].create({
            'name': 'Duplicate Partner 2',
            'email': 'dupe@example.com',
        })
        created = self.env['vuma.data.quality.issue']._cron_scan_data_quality()
        self.assertGreaterEqual(created, 1)
        issue = self.env['vuma.data.quality.issue'].search([
            ('record_key', '=', 'email:dupe@example.com')], limit=1)
        self.assertTrue(issue)
        merge = self.env['vuma.partner.merge.request'].create({
            'name': 'Merge duplicate',
            'company_id': self.company.id,
            'source_partner_id': p3.id,
            'target_partner_id': p2.id,
            'issue_id': issue.id,
        })
        merge.action_approve()
        merge.action_apply_merge()
        self.assertEqual(merge.state, 'completed')
        self.assertIn('Duplicate Partner', merge.source_name or '')
