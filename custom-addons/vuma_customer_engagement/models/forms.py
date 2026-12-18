# -*- coding: utf-8 -*-
"""Versioned digital customer forms with re-signing and durable storage."""
import base64
import hashlib
import json
import logging
import os
import secrets

import requests
from markupsafe import escape

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

PROTECTED_SIGNED_FIELDS = {
    'partner_id', 'template_id', 'data_json', 'previous_id', 'revision',
    'template_version', 'declaration', 'company_id',
}


class VumaFormTemplate(models.Model):
    _name = 'vuma.form.template'
    _description = 'Customer Form Template'
    _inherit = ['mail.thread']

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    form_type = fields.Selection(
        [('credit_application', 'Credit Application'),
         ('acknowledgment_debt', 'Acknowledgement of Debt'),
         ('custom', 'Other Customer Form')],
        required=True, default='custom')
    version = fields.Integer(default=1, required=True)
    active = fields.Boolean(default=True)
    field_schema = fields.Text(
        string='Fields (JSON)', required=True,
        help='JSON list of fields: [{"name": "vat_no", "label": "VAT No", '
             '"type": "text", "required": true}]. Types: text, textarea, '
             'email, phone, number, date, select, checkbox.')
    declaration = fields.Html(
        string='Declaration', help='Text shown above the signature pad.')
    requires_signature = fields.Boolean(default=True)
    amendment_requires_resign = fields.Boolean(
        default=True, help='Any change creates a new revision that the customer must sign again.')

    _vuma_form_template_code_version = models.Constraint(
        'unique(code, version)',
        'A template with this code and version already exists.')

    def _fields_spec(self):
        self.ensure_one()
        try:
            schema = json.loads(self.field_schema or '[]')
        except ValueError as exc:
            raise ValidationError(_('Invalid form field schema: %s', exc))
        if not isinstance(schema, list):
            raise ValidationError(_('The form field schema must be a JSON list.'))
        return schema

    def action_new_version(self):
        """Create an editable template version; live forms keep their version."""
        for template in self:
            new = template.copy({
                'version': template.version + 1,
                'active': True,
            })
            template.active = False
            template.message_post(body=_('Superseded by template version %s.', new.version))
        return True


class VumaCustomerForm(models.Model):
    _name = 'vuma.customer.form'
    _description = 'Customer Digital Form'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'partner_id, revision desc, id desc'
    _rec_name = 'name'

    name = fields.Char(default=lambda self: _('New'), required=True, readonly=True, copy=False)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True,
        domain="[('customer_rank','>',0), ('parent_id','=',False)]")
    template_id = fields.Many2one(
        'vuma.form.template', string='Form Template', required=True,
        domain="[('active','=',True)]")
    form_type = fields.Selection(related='template_id.form_type', store=True, readonly=True)
    template_version = fields.Integer(string='Template Version', default=1, required=True)
    revision = fields.Integer(default=1, required=True)
    previous_id = fields.Many2one('vuma.customer.form', string='Amends', readonly=True, index=True)
    amendment_ids = fields.One2many('vuma.customer.form', 'previous_id', string='Amendments')
    state = fields.Selection(
        [('draft', 'Draft'), ('awaiting_signature', 'Awaiting Signature'),
         ('signed', 'Signed'), ('superseded', 'Superseded'), ('cancelled', 'Cancelled')],
        default='draft', required=True, tracking=True, index=True)
    is_current = fields.Boolean(string='Current Version', default=False, tracking=True)
    data_json = fields.Text(string='Form Data (JSON)', default='{}')
    data_display_html = fields.Html(
        string='Form Data', compute='_compute_data_display_html', sanitize=False)
    declaration = fields.Html(string='Declaration')
    signature_required = fields.Boolean(default=True)
    signature_image = fields.Image(string='Customer Signature', attachment=True, copy=False)
    signed_by = fields.Char(readonly=True, copy=False)
    signed_by_email = fields.Char(readonly=True, copy=False)
    signed_on = fields.Datetime(readonly=True, copy=False)
    signed_ip = fields.Char(readonly=True, copy=False)
    document_hash = fields.Char(string='Signed Document Hash', readonly=True, copy=False)
    access_token = fields.Char(default=lambda self: secrets.token_urlsafe(32), copy=False, readonly=True)
    signed_attachment_id = fields.Many2one('ir.attachment', string='Signed PDF', readonly=True, copy=False)
    replica_ids = fields.One2many('vuma.document.replica', 'form_id', string='Storage Copies')
    cloud_saved = fields.Boolean(compute='_compute_storage_state', string='Saved in Cloud')
    local_saved = fields.Boolean(compute='_compute_storage_state', string='Saved on Local Server')
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.customer.form') or _('New')
            if vals.get('template_id') and not vals.get('template_version'):
                template = self.env['vuma.form.template'].browse(vals['template_id'])
                vals['template_version'] = template.version
                vals.setdefault('declaration', template.declaration)
                vals.setdefault('signature_required', template.requires_signature)
                if not vals.get('data_json'):
                    schema = template._fields_spec()
                    vals['data_json'] = json.dumps({
                        f['name']: (False if f.get('type') == 'checkbox' else '')
                        for f in schema})
        return super().create(vals_list)

    def write(self, vals):
        if PROTECTED_SIGNED_FIELDS.intersection(vals):
            for form in self:
                if form.state in ('signed', 'superseded'):
                    raise UserError(_(
                        'Signed form %s is locked. Create an amendment instead.',
                        form.name))
        return super().write(vals)

    @api.depends('data_json', 'template_id.field_schema')
    def _compute_data_display_html(self):
        for form in self:
            try:
                data = json.loads(form.data_json or '{}')
                schema = form.template_id._fields_spec() if form.template_id else []
            except Exception:
                data, schema = {}, []
            labels = {f['name']: f.get('label', f['name']) for f in schema}
            rows = ''.join(
                '<tr><th style="text-align:left;padding:4px 12px 4px 0">%s</th>'
                '<td style="padding:4px 0">%s</td></tr>'
                % (escape(labels.get(key, key)), escape(data.get(key, '')))
                for key in (labels or data))
            form.data_display_html = '<table>%s</table>' % rows if rows else '<p>No data.</p>'

    @api.depends('replica_ids.kind', 'replica_ids.state')
    def _compute_storage_state(self):
        for form in self:
            form.cloud_saved = any(
                r.kind == 'cloud' and r.state == 'saved' for r in form.replica_ids)
            form.local_saved = any(
                r.kind == 'local' and r.state == 'saved' for r in form.replica_ids)

    def _portal_ensure_token(self):
        self.ensure_one()
        if not self.access_token:
            self.sudo().write({'access_token': secrets.token_urlsafe(32)})
        return self.access_token

    def _signing_url(self):
        self.ensure_one()
        base = self.env['ir.config_parameter'].sudo().get_str('web.base.url')
        return '%s/vuma/forms/%s/sign?access_token=%s' % (
            base, self.id, self._portal_ensure_token())

    def _get_data(self):
        self.ensure_one()
        try:
            data = json.loads(self.data_json or '{}')
        except ValueError:
            raise UserError(_('The form data is not valid JSON.'))
        return data if isinstance(data, dict) else {}

    def _validate_submission(self):
        self.ensure_one()
        data = self._get_data()
        errors = []
        for field in self.template_id._fields_spec():
            name = field.get('name')
            if not name:
                continue
            value = data.get(name)
            required = field.get('required')
            empty = value is None or value is False or str(value).strip() == ''
            if required and empty:
                errors.append(_('%s is required.', field.get('label', name)))
                continue
            if empty:
                continue
            ftype = field.get('type')
            if ftype == 'number':
                try:
                    float(value)
                except (TypeError, ValueError):
                    errors.append(_('%s must be a number.', field.get('label', name)))
            elif ftype == 'email' and '@' not in str(value):
                errors.append(_('%s must be a valid email address.', field.get('label', name)))
            elif ftype == 'select' and field.get('options') \
                    and value not in field['options']:
                errors.append(_('%s has an invalid selection.', field.get('label', name)))
        if errors:
            raise ValidationError('\n'.join(errors))

    def action_submit_for_signature(self):
        for form in self:
            if form.state not in ('draft',):
                raise UserError(_('Only draft forms can be sent for signature.'))
            form._validate_submission()
            form.write({'state': 'awaiting_signature'})
            form.message_post(body=_(
                'Awaiting customer signature: %s', form._signing_url()))
        return True

    def action_create_amendment(self):
        """Amend a signed form. The amended values must be signed again; the
        previous signature is never copied or reused."""
        self.ensure_one()
        if self.state != 'signed':
            raise UserError(_('Only a signed form can be amended.'))
        existing = self.search([
            ('previous_id', '=', self.id),
            ('state', 'in', ('draft', 'awaiting_signature')),
        ], limit=1)
        if existing:
            raise UserError(_(
                'Amendment %(name)s is already in progress. Continue that '
                'draft instead of creating another.', name=existing.name))
        amendment = self.copy({
            'name': _('New'),
            'revision': self.revision + 1,
            'previous_id': self.id,
            'state': 'draft',
            'is_current': False,
            'template_id': self.template_id.id,
            'template_version': self.template_id.version,
            'data_json': self.data_json,
            'signature_image': False,
            'signed_by': False,
            'signed_by_email': False,
            'signed_on': False,
            'signed_ip': False,
            'document_hash': False,
            'signed_attachment_id': False,
            'access_token': secrets.token_urlsafe(32),
            'replica_ids': [Command.clear()],
        })
        amendment.message_post(body=_(
            'Amendment created from revision %(rev)s (%(prev)s). A fresh '
            'customer signature is required.', rev=self.revision, prev=self.name))
        self.message_post(body=_(
            'Amendment %s created; this signed version remains in force until '
            'the amendment is signed.', amendment.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vuma.customer.form',
            'res_id': amendment.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def _canonical_payload(self, name, signed_on):
        self.ensure_one()
        previous_hash = self.previous_id.document_hash if self.previous_id else False
        data = self._get_data()
        return {
            'form': self.template_id.code,
            'template_version': self.template_version,
            'revision': self.revision,
            'previous_hash': previous_hash or None,
            'customer_id': self.partner_id.id,
            'data': data,
            'declaration': self.declaration or '',
            'signed_by': name,
        }

    def action_sign(self, name, signature, email=False, ip=False):
        """Sign and archive the form. Caller is normally the portal controller."""
        self.ensure_one()
        if not (name or '').strip():
            raise ValidationError(_('Please enter the name of the signer.'))
        if self.signature_required and not signature:
            raise ValidationError(_('Please draw your signature before submitting.'))
        if self.state not in ('draft', 'awaiting_signature'):
            raise ValidationError(_('This form is not open for signature.'))
        self._validate_submission()
        now = fields.Datetime.now()
        payload = self._canonical_payload(name.strip(), now)
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
        ).hexdigest()
        if not signature and not self.signature_required:
            signature = False
        self.write({
            'signature_image': signature or False,
            'signed_by': name.strip(),
            'signed_by_email': email or False,
            'signed_on': now,
            'signed_ip': ip or False,
            'document_hash': digest,
            'state': 'signed',
            'is_current': True,
        })
        # Supersede the previous signed revision only after the new one is signed.
        if self.previous_id and self.previous_id.state == 'signed':
            self.previous_id.write({'state': 'superseded', 'is_current': False})
        self.search([
            ('partner_id', '=', self.partner_id.id),
            ('template_id', '=', self.template_id.id),
            ('id', '!=', self.id),
            ('is_current', '=', True),
            ('state', '=', 'signed'),
        ]).write({'is_current': False})
        self._archive_signed_form()
        self.message_post(body=_(
            'Signed by %(who)s. Document hash: %(hash)s',
            who=self.signed_by, hash=digest))
        return True

    def _render_pdf(self):
        self.ensure_one()
        report = self.env.ref('vuma_customer_engagement.action_report_customer_form')
        pdf, _rtype = report._render_qweb_pdf(
            'vuma_customer_engagement.action_report_customer_form', self.ids)
        return pdf

    def _archive_signed_form(self):
        """Store the signed PDF in the customer profile and replicate it to the
        local server. A failed replica stays pending and is retried by cron; it
        never invalidates an otherwise completed signature.
        """
        self.ensure_one()
        pdf = self._render_pdf()
        checksum = hashlib.sha256(pdf).hexdigest()
        attachment = self.env['ir.attachment'].sudo().create({
            'name': '%s - %s rev %s.pdf' % (
                self.template_id.name, self.partner_id.name, self.revision),
            'raw': pdf,
            'mimetype': 'application/pdf',
            'res_model': 'res.partner',
            'res_id': self.partner_id.id,
        })
        self.sudo().write({'signed_attachment_id': attachment.id})
        self.env['vuma.document.replica'].sudo().create({
            'form_id': self.id,
            'kind': 'cloud',
            'state': 'saved',
            'uri': 'odoo:ir.attachment/%s' % attachment.id,
            'checksum': checksum,
            'synced_on': fields.Datetime.now(),
        })
        replica = self.env['vuma.document.replica'].sudo().create({
            'form_id': self.id,
            'kind': 'local',
            'state': 'pending',
            'checksum': checksum,
        })
        replica._save_local(pdf)
        self.env['vuma.comm.dispatch'].sudo()._queue(
            partner=self.partner_id, document_type='form', res_model='vuma.customer.form',
            res_id=self.id, revision='%s-%s' % (self.revision, checksum[:12]),
            channel='email', recipient=self.signed_by_email or self.partner_id.email,
            subject='Signed %s — %s' % (self.template_id.name, self.partner_id.name),
            body='<p>Dear %s,</p><p>Attached is the signed %s (revision %s).</p>'
                 '<p>Kind regards,<br/>Vuma Retail</p>' % (
                     self.partner_id.name, self.template_id.name.lower(), self.revision),
            attachment=attachment,
        ).action_send()

    def action_view_replicas(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Storage Copies'),
            'res_model': 'vuma.document.replica',
            'view_mode': 'list,form',
            'domain': [('form_id', '=', self.id)],
        }

    def action_send_for_signature(self):
        self.ensure_one()
        dispatch = self.env['vuma.comm.dispatch'].sudo()._queue(
            partner=self.partner_id, document_type='form', res_model='vuma.customer.form',
            res_id=self.id, revision='request-%s' % self.revision, channel='email',
            recipient=self.partner_id.email,
            subject='Please sign: %s' % self.template_id.name,
            body='<p>Dear %s,</p><p>Please complete and sign the %s using this '
                 'secure link:</p><p><a href="%s">%s</a></p>' % (
                     self.partner_id.name, self.template_id.name, self._signing_url(),
                     self._signing_url()))
        dispatch.action_send()
        self.write({'state': 'awaiting_signature'})
        return True

    @api.model
    def _cron_retry_replicas(self):
        pending = self.env['vuma.document.replica'].sudo().search([
            ('state', '!=', 'saved'), ('form_id', '!=', False)])
        for replica in pending:
            replica._retry()
        return True


class VumaDocumentReplica(models.Model):
    _name = 'vuma.document.replica'
    _description = 'Document Storage Replica'
    _order = 'id desc'

    form_id = fields.Many2one('vuma.customer.form', required=True, ondelete='cascade', index=True)
    kind = fields.Selection([('cloud', 'Cloud / Customer Profile'),
                             ('local', 'Local Server')], required=True)
    state = fields.Selection(
        [('pending', 'Pending'), ('saved', 'Saved'), ('failed', 'Failed')],
        default='pending', required=True)
    uri = fields.Char(string='Storage Location')
    checksum = fields.Char()
    error = fields.Text()
    synced_on = fields.Datetime()

    def _local_root(self):
        root = self.env['ir.config_parameter'].sudo().get_str(
            'vuma_engagement.local_storage_path', '')
        if not root:
            from odoo.tools import config
            root = os.path.join(config['data_dir'], 'vuma_documents')
        return root

    def _retry(self):
        for replica in self:
            if replica.kind == 'local' and replica.form_id.signed_attachment_id:
                pdf = bytes(replica.form_id.signed_attachment_id.raw)
                replica._save_local(pdf)
            elif replica.kind == 'cloud':
                replica.write({
                    'state': 'saved',
                    'uri': 'odoo:ir.attachment/%s' % replica.form_id.signed_attachment_id.id,
                    'synced_on': fields.Datetime.now(), 'error': False,
                })

    def _save_local(self, pdf):
        self.ensure_one()
        try:
            root = os.path.abspath(self._local_root())
            folder = os.path.join(
                root, 'customer_%s' % self.form_id.partner_id.id,
                'form_%s' % self.form_id.id)
            os.makedirs(folder, exist_ok=True)
            filename = '%s_rev%s_%s.pdf' % (
                self.form_id.template_id.code, self.form_id.revision, (self.checksum or '')[:12])
            path = os.path.join(folder, filename)
            if os.path.exists(path):
                with open(path, 'rb') as handle:
                    existing = handle.read()
                if hashlib.sha256(existing).hexdigest() != self.checksum:
                    raise UserError(_('Local file checksum does not match the signed form.'))
            else:
                tmp = path + '.tmp'
                with open(tmp, 'wb') as handle:
                    handle.write(pdf)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
            with open(path, 'rb') as handle:
                if hashlib.sha256(handle.read()).hexdigest() != self.checksum:
                    raise UserError(_('Local copy verification failed.'))
            self.write({
                'state': 'saved', 'uri': path, 'error': False,
                'synced_on': fields.Datetime.now(),
            })
        except Exception as exc:
            _logger.exception('Could not save local replica for form %s', self.form_id.id)
            self.write({'state': 'failed', 'error': str(exc)})
        return self.state

    def action_retry(self):
        self._retry()
        return True
