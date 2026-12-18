# -*- coding: utf-8 -*-
"""Omnichannel document delivery log and providers."""
import hashlib
import hmac
import json
import logging

import requests

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class VumaCommDispatch(models.Model):
    _name = 'vuma.comm.dispatch'
    _description = 'Customer Document Dispatch'
    _inherit = ['mail.thread']
    _order = 'create_date desc, id desc'

    partner_id = fields.Many2one('res.partner', string='Customer', required=True, index=True)
    document_type = fields.Selection(
        [('statement', 'Statement'), ('invoice', 'Invoice'),
         ('credit_note', 'Credit Note'), ('pod', 'Signed POD'),
         ('form', 'Signed Form'), ('damage', 'Damage / Uplift')],
        required=True, index=True)
    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True, index=True)
    revision = fields.Char(help='Document revision/date; a new revision is a new send.')
    channel = fields.Selection([('email', 'Email'), ('whatsapp', 'WhatsApp')],
                               required=True, index=True)
    recipient = fields.Char(required=True)
    extra_cc = fields.Char(string='CC', help='Comma-separated copy recipients.')
    subject = fields.Char()
    body = fields.Text()
    attachment_id = fields.Many2one('ir.attachment', string='Attachment', ondelete='set null')
    status = fields.Selection(
        [('queued', 'Queued'), ('sent', 'Sent'), ('delivered', 'Delivered'),
         ('read', 'Read'), ('failed', 'Failed'), ('blocked', 'Blocked')],
        default='queued', required=True, index=True, tracking=True, copy=False)
    provider_message_id = fields.Char(copy=False, index=True)
    mail_id = fields.Many2one('mail.mail', string='Email', readonly=True, copy=False)
    error = fields.Text(copy=False)
    attempts = fields.Integer(default=0, copy=False)
    last_attempt_on = fields.Datetime(copy=False)
    sent_at = fields.Datetime(copy=False)
    delivered_at = fields.Datetime(copy=False)
    dedupe_key = fields.Char(required=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _vuma_comm_dedupe = models.Constraint(
        'unique(dedupe_key)', 'This document was already queued for this channel.')

    @api.model
    def _queue(self, partner, document_type, res_model, res_id, revision, channel,
               recipient, subject=False, body=False, attachment=False, extra_cc=None):
        key = '%s:%s:%s:%s:%s:%s' % (
            document_type, res_model, res_id, revision or '', channel, (recipient or '').lower())
        existing = self.sudo().search([('dedupe_key', '=', key)], limit=1)
        if existing:
            return existing
        vals = {
            'partner_id': partner.id,
            'document_type': document_type,
            'res_model': res_model,
            'res_id': res_id,
            'revision': str(revision or ''),
            'channel': channel,
            'recipient': recipient,
            'extra_cc': ', '.join(extra_cc or []),
            'subject': subject,
            'body': body,
            'attachment_id': attachment.id if attachment else False,
            'dedupe_key': key,
        }
        try:
            with self.env.cr.savepoint():
                return self.sudo().create(vals)
        except Exception:
            # Concurrent queueing of the same document: return the winner.
            return self.sudo().search([('dedupe_key', '=', key)], limit=1)

    def action_send(self):
        for dispatch in self:
            if dispatch.status in ('sent', 'delivered', 'read'):
                continue
            dispatch._send_one()
        return True

    def _send_one(self):
        self.ensure_one()
        self.attempts += 1
        self.last_attempt_on = fields.Datetime.now()
        try:
            if self.channel == 'email':
                self._send_email()
            else:
                self._send_whatsapp()
        except Exception as exc:  # provider/network errors must be visible, not fatal
            _logger.exception('Vuma dispatch %s failed', self.id)
            self.write({'status': 'failed', 'error': str(exc)})
        return self.status

    def _ensure_attachment(self):
        self.ensure_one()
        if self.attachment_id:
            return self.attachment_id
        report_xmlid = {
            'invoice': 'account.report_invoice',
            'credit_note': 'account.report_invoice',
            'pod': 'vuma_retail_ops.action_report_pod',
        }.get(self.document_type)
        if not report_xmlid:
            return self.env['ir.attachment']
        report = self.env.ref(report_xmlid)
        pdf, _rtype = report._render_qweb_pdf(report_xmlid, [self.res_id])
        record = self.env[self.res_model].sudo().browse(self.res_id)
        attachment = self.env['ir.attachment'].sudo().create({
            'name': '%s - %s.pdf' % (dict(self._fields['document_type'].selection).get(
                self.document_type), record.display_name),
            'raw': pdf,
            'mimetype': 'application/pdf',
            'res_model': self.res_model,
            'res_id': self.res_id,
        })
        self.attachment_id = attachment
        return attachment

    def _send_email(self):
        self.ensure_one()
        attachment = self._ensure_attachment()
        record = self.env[self.res_model].sudo().browse(self.res_id)
        recipients = self.partner_id._vuma_document_recipients()
        cc = [c.strip() for c in (self.extra_cc or '').split(',') if c.strip()]
        # Re-check contacts and representative at send time, so changes made
        # after queueing are respected and duplicates are removed.
        email_to = self.recipient or recipients['email_to']
        cc = [e for e in cc + recipients['email_cc'] if e and e.lower() != (email_to or '').lower()]
        seen = set()
        cc = [e for e in cc if not (e.lower() in seen or seen.add(e.lower()))]
        mail = self.env['mail.mail'].sudo().create({
            'subject': self.subject or self._default_subject(record),
            'body_html': self.body or self._default_body(record),
            'email_to': email_to,
            'email_cc': ', '.join(cc) or False,
            'email_from': self.company_id.email or self.env.user.email or False,
            'attachment_ids': [Command.link(attachment.id)] if attachment else [],
            'model': self.res_model,
            'res_id': self.res_id,
            'auto_delete': False,
        })
        # Queueing in Odoo is asynchronous; the provider is the mail server.
        # A failure reported later by the mail queue is copied back to us.
        mail.send(auto_commit=False)
        self.write({
            'recipient': email_to or self.recipient,
            'extra_cc': ', '.join(cc),
            'mail_id': mail.id,
            'status': 'failed' if mail.state == 'exception' else 'sent',
            'error': mail.failure_reason if mail.state == 'exception' else False,
            'sent_at': fields.Datetime.now() if mail.state != 'exception' else False,
        })
        if record and hasattr(record, 'message_post'):
            record.message_post(body=_(
                'Document emailed to %(to)s%(cc)s via delivery log #%(id)s.',
                to=email_to or '-', cc=(' (CC %s)' % ', '.join(cc)) if cc else '',
                id=self.id))

    def _default_subject(self, record):
        labels = dict(self._fields['document_type'].selection)
        return 'Vuma %s — %s' % (labels.get(self.document_type, 'document'), record.display_name)

    def _default_body(self, record):
        labels = dict(self._fields['document_type'].selection)
        return (
            '<p>Dear %s,</p><p>Please find attached the %s for %s.</p>'
            '<p>Kind regards,<br/>Vuma Retail</p>'
            % (self.partner_id.name, labels.get(self.document_type, 'document').lower(),
               record.display_name))

    # -------------------------------------------------------------- WhatsApp
    @api.model
    def _whatsapp_config(self):
        params = self.env['ir.config_parameter'].sudo()
        return {
            'enabled': params.get_str('vuma_engagement.whatsapp_enabled', '0') == '1',
            'token': params.get_str('vuma_engagement.whatsapp_token', ''),
            'phone_number_id': params.get_str('vuma_engagement.whatsapp_phone_number_id', ''),
            'version': params.get_str('vuma_engagement.whatsapp_version', 'v20.0'),
            'template': params.get_str('vuma_engagement.whatsapp_template', 'vuma_document'),
            'verify_template': params.get_str(
                'vuma_engagement.whatsapp_verify_template', 'vuma_verify_number'),
            'lang': params.get_str('vuma_engagement.whatsapp_language', 'en'),
            'app_secret': params.get_str('vuma_engagement.whatsapp_app_secret', ''),
            'base_url': params.get_str('web.base.url', 'http://localhost:8069'),
        }

    def _send_whatsapp(self):
        self.ensure_one()
        config = self._whatsapp_config()
        if not config['enabled'] or not config['token'] or not config['phone_number_id']:
            self.write({'status': 'blocked',
                        'error': 'WhatsApp provider is not configured.'})
            return
        if self.partner_id.vuma_whatsapp_state != 'verified' \
                or self.partner_id.vuma_whatsapp_e164 != self.recipient:
            self.write({'status': 'blocked',
                        'error': 'WhatsApp number is not verified for this customer.'})
            return
        # A business-initiated message uses an approved template. Include the
        # secure portal link, not an unrestricted PDF URL.
        link = self._document_link()
        payload = {
            'messaging_product': 'whatsapp',
            'to': self.recipient.lstrip('+'),
            'type': 'template',
            'template': {
                'name': config['template'],
                'language': {'code': config['lang']},
                'components': [{
                    'type': 'body',
                    'parameters': [
                        {'type': 'text', 'text': self.partner_id.name or 'Customer'},
                        {'type': 'text', 'text': link},
                    ],
                }],
            },
        }
        response = requests.post(
            'https://graph.facebook.com/%(version)s/%(phone_id)s/messages' % {
                'version': config['version'], 'phone_id': config['phone_number_id']},
            headers={'Authorization': 'Bearer %s' % config['token'],
                     'Content-Type': 'application/json'},
            json=payload, timeout=20)
        data = response.json() if response.content else {}
        if response.status_code >= 300:
            raise UserError(_('WhatsApp rejected the message: %s', data))
        message_id = ((data.get('messages') or [{}])[0]).get('id')
        self.write({
            'provider_message_id': message_id,
            'status': 'sent',
            'sent_at': fields.Datetime.now(),
            'error': False,
        })

    def _document_link(self):
        self.ensure_one()
        base = self._whatsapp_config()['base_url'].rstrip('/')
        if self.document_type == 'statement':
            return self.partner_id._vuma_statement_link()
        if self.document_type == 'form' and self.res_model == 'vuma.customer.form':
            form = self.env['vuma.customer.form'].sudo().browse(self.res_id)
            return '%s/vuma/forms/%s/signed?access_token=%s' % (
                base, form.id, form._portal_ensure_token())
        if self.document_type == 'pod':
            picking = self.env['stock.picking'].sudo().browse(self.res_id)
            return '%s/vuma/pod/%s/%s' % (base, picking.id, picking.vuma_pod_token)
        if self.res_model == 'account.move':
            move = self.env['account.move'].sudo().browse(self.res_id)
            return '%s/my/invoices/%s?access_token=%s' % (
                base, move.id, move._portal_ensure_token())
        return base

    @api.model
    def _whatsapp_post(self, to, template, params):
        config = self._whatsapp_config()
        if not config['enabled'] or not config['token'] or not config['phone_number_id']:
            return False
        payload = {
            'messaging_product': 'whatsapp',
            'to': to.lstrip('+'),
            'type': 'template',
            'template': {
                'name': template,
                'language': {'code': config['lang']},
                'components': [{'type': 'body', 'parameters': [
                    {'type': 'text', 'text': p} for p in params]}],
            },
        }
        response = requests.post(
            'https://graph.facebook.com/%(version)s/%(phone_id)s/messages' % {
                'version': config['version'], 'phone_id': config['phone_number_id']},
            headers={'Authorization': 'Bearer %s' % config['token'],
                     'Content-Type': 'application/json'},
            json=payload, timeout=20)
        if response.status_code >= 300:
            _logger.warning('WhatsApp verification send failed: %s', response.text)
            return False
        return True

    @api.model
    def _send_whatsapp_verification(self, partner, code):
        config = self._whatsapp_config()
        return self._whatsapp_post(
            partner.vuma_whatsapp_e164, config['verify_template'], [code])

    @api.model
    def _process_webhook(self, payload, signature=None, raw_body=None):
        """Apply Meta Cloud API delivery receipts and inbound replies.

        Never trust a webhook without a valid signature when an app secret is
        configured. Statuses are idempotent: a late receipt never moves a
        message backwards.
        """
        config = self._whatsapp_config()
        if config['app_secret']:
            expected = 'sha256=' + hmac.new(
                config['app_secret'].encode(), (raw_body or b''), hashlib.sha256).hexdigest()
            if not signature or not hmac.compare_digest(expected, signature):
                raise UserError(_('Invalid WhatsApp webhook signature.'))
        rank = {'sent': 1, 'delivered': 2, 'read': 3}
        processed = 0
        for entry in payload.get('entry', []):
            for change in entry.get('changes', []):
                value = change.get('value', {})
                for status in value.get('statuses', []):
                    dispatch = self.sudo().search([
                        ('provider_message_id', '=', status.get('id')),
                        ('channel', '=', 'whatsapp'),
                    ], limit=1)
                    if not dispatch:
                        continue
                    new = status.get('status')
                    if new == 'failed':
                        errors = status.get('errors') or []
                        dispatch.write({
                            'status': 'failed',
                            'error': json.dumps(errors)[:2000] or 'Provider reported failure',
                        })
                    elif new in rank and rank[new] >= rank.get(dispatch.status, 0):
                        vals = {'status': new}
                        if new == 'delivered':
                            vals['delivered_at'] = fields.Datetime.now()
                        dispatch.write(vals)
                    processed += 1
                for message in value.get('messages', []):
                    sender = '+' + ''.join(c for c in message.get('from', '') if c.isdigit())
                    partner = self.env['res.partner'].sudo().search([
                        ('vuma_whatsapp_e164', '=', sender)], limit=1)
                    if not partner:
                        continue
                    text = ''
                    for item in message.get('interactive', {}).get('button_reply', {}).values():
                        text += ' %s' % item
                    for item in message.get('button', {}).values():
                        text += ' %s' % item
                    text = (message.get('text', {}).get('body') or text or '').strip()
                    upper = text.upper()
                    if upper in ('STOP', 'UNSUBSCRIBE', 'OPT OUT'):
                        partner.sudo().write({
                            'vuma_whatsapp_state': 'opted_out',
                            'vuma_whatsapp_verification_code': False,
                        })
                    elif partner.vuma_whatsapp_state == 'pending' \
                            and partner.vuma_whatsapp_verification_code \
                            and partner.vuma_whatsapp_verification_code in text:
                        partner.sudo().action_vuma_confirm_whatsapp(
                            partner.vuma_whatsapp_verification_code)
                    processed += 1
        return processed

    @api.model
    def _cron_process_dispatches(self):
        pending = self.sudo().search([
            ('status', 'in', ('queued', 'failed')),
            ('attempts', '<', 5),
            '|', ('last_attempt_on', '=', False),
            ('last_attempt_on', '<', fields.Datetime.subtract(fields.Datetime.now(), minutes=10)),
        ], limit=100)
        for dispatch in pending:
            dispatch._send_one()
        # Reflect asynchronous email failures.
        for dispatch in self.sudo().search([('mail_id.state', '=', 'exception'),
                                            ('status', '=', 'sent')]):
            dispatch.write({'status': 'failed',
                            'error': dispatch.mail_id.failure_reason})
        return True


class AccountMoveAutoSend(models.Model):
    _inherit = 'account.move'

    def action_post(self):
        result = super().action_post()
        if self.env['ir.config_parameter'].sudo().get_str(
                'vuma_engagement.auto_send', '1') != '1':
            return result
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund') or move.state != 'posted':
                continue
            partner = move.partner_id
            if not partner.vuma_auto_send_documents:
                continue
            email_to, email_cc = partner._vuma_email_envelope()
            if not email_to:
                continue
            doc_type = 'credit_note' if move.move_type == 'out_refund' else 'invoice'
            self.env['vuma.comm.dispatch'].sudo()._queue(
                partner=partner, document_type=doc_type, res_model='account.move',
                res_id=move.id, revision=move.name or str(move.id),
                channel='email',
                recipient=email_to, extra_cc=email_cc,
            )
        return result


class StockPickingAutoSend(models.Model):
    _inherit = 'stock.picking'

    def action_vuma_capture_pod(self, vals=None):
        result = super().action_vuma_capture_pod(vals)
        if self.env['ir.config_parameter'].sudo().get_str(
                'vuma_engagement.auto_send', '1') != '1':
            return result
        for picking in self:
            if picking.vuma_pod_state != 'captured' or not picking.partner_id:
                continue
            partner = picking.partner_id
            if not partner.vuma_auto_send_documents:
                continue
            email_to, email_cc = partner._vuma_email_envelope()
            if not email_to:
                continue
            self.env['vuma.comm.dispatch'].sudo()._queue(
                partner=partner, document_type='pod', res_model='stock.picking',
                res_id=picking.id, revision=str(picking.vuma_pod_signed_on or ''),
                channel='email', recipient=email_to, extra_cc=email_cc,
            )
        return result

    def action_vuma_email_pod(self):
        """Route the existing manual button through the same logged sender."""
        for picking in self:
            partner = picking.partner_id
            email_to, email_cc = partner._vuma_email_envelope()
            if not email_to:
                raise UserError(_('The customer has no email address.'))
            dispatch = self.env['vuma.comm.dispatch'].sudo()._queue(
                partner=partner, document_type='pod', res_model='stock.picking',
                res_id=picking.id, revision='manual:%s' % fields.Datetime.now(),
                channel='email', recipient=email_to, extra_cc=email_cc,
            )
            dispatch.action_send()
        return True
