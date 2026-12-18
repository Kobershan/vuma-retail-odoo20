# -*- coding: utf-8 -*-
"""End-to-end model tests for customer engagement features."""
import base64
import hashlib
import json
import os
import tempfile
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

PNG_B64 = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/6X8'
    '7ioAAAAASUVORK5CYII=')


def _fake_email(self):
    self.write({'status': 'sent', 'sent_at': fields.Datetime.now(), 'error': False})


def _fake_whatsapp(self):
    self.write({'status': 'sent', 'sent_at': fields.Datetime.now(),
                'provider_message_id': 'wamid.test', 'error': False})


@tagged('post_install', '-at_install')
class VumaEngagementTest(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rep = cls.env.ref('base.user_admin')
        cls.rep.partner_id.email = 'rep@vuma.test'
        cls.customer = cls.env['res.partner'].create({
            'name': 'Engagement Customer', 'customer_rank': 1,
            'email': 'accounts@customer.test', 'country_id': cls.env.ref('base.za').id,
            'vuma_account_rep_id': cls.rep.id,
        })
        cls.contact = cls.env['res.partner'].create({
            'name': 'Buyer One', 'parent_id': cls.customer.id, 'type': 'contact',
            'email': 'buyer@customer.test',
        })
        cls.private_contact = cls.env['res.partner'].create({
            'name': 'Private Contact', 'parent_id': cls.customer.id, 'type': 'contact',
            'email': 'private@customer.test', 'vuma_doc_contact': False,
        })

    # ---------------------------------------------------------------- channels
    def test_recipients_include_contacts_and_rep(self):
        recipients = self.customer._vuma_document_recipients()
        self.assertEqual(recipients['email_to'], 'accounts@customer.test')
        self.assertIn('buyer@customer.test', recipients['email_cc'])
        self.assertIn('rep@vuma.test', recipients['email_cc'])
        self.assertNotIn('private@customer.test', recipients['email_cc'])
        # Duplicate addresses are removed.
        self.assertEqual(len(recipients['email_cc']), len(set(recipients['email_cc'])))

    def test_whatsapp_requires_confirmed_verification(self):
        self.assertEqual(
            self.customer._vuma_normalize_phone('082 123 4567', self.env.ref('base.za')),
            '+27821234567')
        self.customer.vuma_whatsapp_number = '082 123 4567'
        self.customer._vuma_sync_whatsapp_number()
        self.assertEqual(self.customer.vuma_whatsapp_e164, '+27821234567')
        self.assertEqual(self.customer.vuma_whatsapp_state, 'unverified')
        Dispatch = type(self.env['vuma.comm.dispatch'])
        with patch.object(Dispatch, '_whatsapp_post', return_value=True):
            self.customer.action_vuma_send_whatsapp_verification()
        self.assertEqual(self.customer.vuma_whatsapp_state, 'pending')
        code = self.customer.sudo().vuma_whatsapp_verification_code
        self.assertTrue(code)
        with self.assertRaises(UserError):
            self.customer.action_vuma_confirm_whatsapp('000000')
        self.customer.action_vuma_confirm_whatsapp(code)
        self.assertEqual(self.customer.vuma_whatsapp_state, 'verified')

    # -------------------------------------------------------------- statements
    def test_statement_sends_email_and_whatsapp_and_records_sent(self):
        self.customer.write({
            'vuma_whatsapp_e164': '+27821234567',
            'vuma_whatsapp_state': 'verified',
        })
        attachment = self.env['ir.attachment'].create({
            'name': 'Statement - test.pdf', 'raw': b'%PDF-1.4 test',
            'mimetype': 'application/pdf', 'res_model': 'res.partner',
            'res_id': self.customer.id,
        })
        Dispatch = type(self.env['vuma.comm.dispatch'])
        with patch.object(type(self.customer), '_vuma_render_statement', return_value=attachment), \
                patch.object(Dispatch, '_send_email', _fake_email), \
                patch.object(Dispatch, '_send_whatsapp', _fake_whatsapp):
            sent = self.customer._vuma_send_statement(
                fields.Date.today(), fields.Date.today(), force=True)
            self.assertTrue(sent)
            # A second attempt for the same statement does not duplicate sends.
            self.customer._vuma_send_statement(
                fields.Date.today(), fields.Date.today(), force=True)
        dispatches = self.env['vuma.comm.dispatch'].search([
            ('partner_id', '=', self.customer.id), ('document_type', '=', 'statement')])
        self.assertEqual(set(dispatches.mapped('channel')), {'email', 'whatsapp'})
        self.assertEqual(dispatches.mapped('status'), ['sent', 'sent'])
        self.assertEqual(self.customer.vuma_statement_status, 'sent')
        self.assertEqual(self.customer.vuma_statement_last_sent, fields.Date.today())
        email = dispatches.filtered(lambda d: d.channel == 'email')
        self.assertIn('buyer@customer.test', email.extra_cc)
        self.assertIn('rep@vuma.test', email.extra_cc)
        self.assertNotIn('private@customer.test', email.extra_cc)

    def test_unverified_whatsapp_is_not_used_for_statements(self):
        self.customer.write({
            'vuma_whatsapp_e164': '+27821234567',
            'vuma_whatsapp_state': 'pending',
        })
        attachment = self.env['ir.attachment'].create({
            'name': 'Statement - u.pdf', 'raw': b'%PDF-1.4 test',
            'mimetype': 'application/pdf', 'res_model': 'res.partner',
            'res_id': self.customer.id,
        })
        Dispatch = type(self.env['vuma.comm.dispatch'])
        with patch.object(type(self.customer), '_vuma_render_statement', return_value=attachment), \
                patch.object(Dispatch, '_send_email', _fake_email):
            self.customer._vuma_send_statement(
                fields.Date.today(), fields.Date.today(), force=True)
        channels = self.env['vuma.comm.dispatch'].search([
            ('partner_id', '=', self.customer.id), ('document_type', '=', 'statement')]).mapped('channel')
        self.assertEqual(channels, ['email'])

    # ------------------------------------------------------------------- forms
    def _form_values(self, template):
        values = {}
        for spec in template._fields_spec():
            ftype = spec.get('type')
            if ftype == 'number':
                values[spec['name']] = '25000'
            elif ftype == 'email':
                values[spec['name']] = 'buyer@customer.test'
            elif ftype == 'date':
                values[spec['name']] = '2026-12-31'
            elif ftype == 'select':
                values[spec['name']] = spec['options'][0]
            elif ftype == 'checkbox':
                values[spec['name']] = True
            else:
                values[spec['name']] = 'Test value'
        return values

    def test_form_signing_amendment_resign_and_storage_replicas(self):
        template = self.env.ref('vuma_customer_engagement.form_template_credit_application')
        values = self._form_values(template)
        form = self.env['vuma.customer.form'].create({
            'partner_id': self.customer.id, 'template_id': template.id,
            'data_json': json.dumps(values),
        })
        self.assertEqual(form.state, 'draft')
        with tempfile.TemporaryDirectory() as tempdir:
            self.env['ir.config_parameter'].sudo().set_str(
                'vuma_engagement.local_storage_path', tempdir)
            Dispatch = type(self.env['vuma.comm.dispatch'])
            with patch.object(type(form), '_render_pdf', return_value=b'%PDF-1.4 signed'), \
                    patch.object(Dispatch, '_send_email', _fake_email):
                form.action_submit_for_signature()
                form.action_sign('Thandi Buyer', PNG_B64, email='buyer@customer.test')
                self.assertEqual(form.state, 'signed')
                self.assertTrue(form.is_current)
                self.assertTrue(form.document_hash)
                self.assertEqual(form.signed_attachment_id.res_model, 'res.partner')
                self.assertEqual(form.signed_attachment_id.res_id, self.customer.id)
                local = form.replica_ids.filtered(lambda r: r.kind == 'local')
                self.assertEqual(local.state, 'saved')
                self.assertTrue(os.path.exists(local.uri))
                with open(local.uri, 'rb') as handle:
                    self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), local.checksum)
                cloud = form.replica_ids.filtered(lambda r: r.kind == 'cloud')
                self.assertEqual(cloud.state, 'saved')
                with self.assertRaises(UserError):
                    form.write({'data_json': json.dumps(values)})

                action = form.action_create_amendment()
                amendment = self.env['vuma.customer.form'].browse(action['res_id'])
                self.assertEqual(amendment.state, 'draft')
                self.assertEqual(amendment.previous_id, form)
                self.assertEqual(amendment.revision, 2)
                self.assertEqual(form.state, 'signed')  # old still in force until re-signed
                self.assertFalse(amendment.signature_image)
                changed = amendment._get_data()
                changed['credit_limit'] = '50000'
                amendment.write({'data_json': json.dumps(changed)})
                amendment.action_submit_for_signature()
                amendment.action_sign('Thandi Buyer', PNG_B64, email='buyer@customer.test')
                self.assertEqual(amendment.state, 'signed')
                self.assertTrue(amendment.is_current)
                self.assertEqual(form.state, 'superseded')
                self.assertFalse(form.is_current)
                self.assertNotEqual(amendment.document_hash, form.document_hash)
                self.assertEqual(
                    len(amendment.replica_ids.filtered(lambda r: r.state == 'saved')), 2)
                # Original signed PDF remains in the profile.
                self.assertTrue(form.signed_attachment_id.exists())

    # ------------------------------------------------------- auto-send + email
    def test_email_dispatch_ccs_contacts_and_rep(self):
        attachment = self.env['ir.attachment'].create({
            'name': 'Invoice.pdf', 'raw': b'%PDF-1.4 test',
            'mimetype': 'application/pdf'})
        dispatch = self.env['vuma.comm.dispatch']._queue(
            partner=self.customer, document_type='statement', res_model='res.partner',
            res_id=self.customer.id, revision='TEST', channel='email',
            recipient='accounts@customer.test', attachment=attachment,
            subject='Invoice', body='<p>Invoice</p>')

        def fake_send(mails, **kwargs):
            mails.write({'state': 'sent'})
            return True

        with patch.object(type(self.env['mail.mail']), 'send', fake_send):
            dispatch.action_send()
        mail = dispatch.mail_id
        self.assertEqual(mail.email_to, 'accounts@customer.test')
        self.assertIn('buyer@customer.test', mail.email_cc)
        self.assertIn('rep@vuma.test', mail.email_cc)
        self.assertNotIn('private@customer.test', mail.email_cc)
        self.assertIn(attachment, mail.attachment_ids)
        self.assertEqual(dispatch.status, 'sent')

    def test_invoice_and_credit_note_auto_queue_on_post(self):
        product = self.env['product.product'].create({
            'name': 'Auto Send Product', 'type': 'service', 'list_price': 100.0,
            'taxes_id': [(6, 0, [])],
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.customer.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id, 'name': product.name,
                'quantity': 1.0, 'price_unit': 100.0, 'tax_ids': [(6, 0, [])],
            })],
        })
        invoice.action_post()
        dispatch = self.env['vuma.comm.dispatch'].search([
            ('res_model', '=', 'account.move'), ('res_id', '=', invoice.id),
            ('document_type', '=', 'invoice')])
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(dispatch.channel, 'email')
        self.assertIn(dispatch.status, ('queued', 'sent'))
        refund = self.env['account.move'].create({
            'move_type': 'out_refund', 'partner_id': self.customer.id,
            'invoice_date': fields.Date.context_today(self),
            'reversed_entry_id': invoice.id,
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id, 'name': product.name,
                'quantity': 1.0, 'price_unit': 50.0, 'tax_ids': [(6, 0, [])],
            })],
        })
        refund.action_post()
        note_dispatch = self.env['vuma.comm.dispatch'].search([
            ('res_model', '=', 'account.move'), ('res_id', '=', refund.id),
            ('document_type', '=', 'credit_note')])
        self.assertEqual(len(note_dispatch), 1)

    # ------------------------------------------------------------ damage/uplift
    def test_damage_photo_mandatory_and_uplift_flow(self):
        product = self.env['product.product'].create({'name': 'Damaged Item', 'type': 'consu'})
        report = self.env['vuma.damage.report'].create({
            'partner_id': self.customer.id, 'reporter_type': 'driver', 'reason': 'transit',
            'line_ids': [(0, 0, {'product_id': product.id, 'quantity': 2})],
        })
        with self.assertRaises(UserError):
            report.action_submit()
        report.add_photo(PNG_B64, caption='Broken carton')
        report.action_submit()
        self.assertEqual(report.state, 'submitted')
        report.action_approve()
        self.assertEqual(report.state, 'approved')
        uplift = report.uplift_id
        self.assertTrue(uplift)
        uplift.action_schedule(driver_id=self.rep.id,
                               scheduled_date=fields.Datetime.now() + timedelta(days=1))
        with self.assertRaises(UserError):
            uplift.action_collect(photo=PNG_B64, signature=False)
        uplift.action_collect(photo=PNG_B64, signature=PNG_B64)
        self.assertEqual(uplift.state, 'collected')
        self.assertEqual(report.state, 'collected')
        uplift.action_receive()
        self.assertEqual(report.state, 'received')

    # ----------------------------------------------------------- appointments
    def test_customer_appointment_tracking_and_overlap(self):
        now = fields.Datetime.now().replace(microsecond=0)
        event = self.env['calendar.event'].vuma_create_booking(
            'customer_visit', self.customer.id, self.rep.id, now, now + timedelta(hours=1),
            purpose='Credit review')
        self.assertEqual(event.vuma_visit_state, 'planned')
        with self.assertRaises(ValidationError):
            self.env['calendar.event'].vuma_create_booking(
                'customer_visit', self.customer.id, self.rep.id,
                now + timedelta(minutes=30), now + timedelta(hours=2), purpose='Clash')
        event.action_vuma_checkin(latitude=-26.2, longitude=28.0)
        self.assertEqual(event.vuma_visit_state, 'checked_in')
        event.write({'vuma_checkin_at': fields.Datetime.now() - timedelta(hours=1)})
        event.action_vuma_checkout(outcome='Agreed plan')
        self.assertEqual(event.vuma_visit_state, 'completed')
        self.assertAlmostEqual(event.vuma_actual_duration, 1.0, places=1)
        self.assertEqual(self.customer.vuma_visit_count_90d, 1)
        self.assertTrue(self.customer.vuma_last_visit_on)

    def test_supplier_booking_and_no_representative_clash(self):
        supplier = self.env['res.partner'].create({'name': 'Supplier Co', 'supplier_rank': 1})
        now = fields.Datetime.now().replace(microsecond=0) + timedelta(days=2)
        event = self.env['calendar.event'].vuma_create_booking(
            'supplier_booking', supplier.id, self.rep.id, now, now + timedelta(hours=1),
            purpose='Delivery slot', supplier_id=supplier.id)
        self.assertEqual(event.vuma_supplier_id, supplier)
        self.assertEqual(event.vuma_appointment_type, 'supplier_booking')
