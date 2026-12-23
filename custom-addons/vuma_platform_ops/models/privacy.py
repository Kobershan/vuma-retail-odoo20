# -*- coding: utf-8 -*-
"""POPIA privacy requests, data map, data quality and partner merge."""
import base64
import csv
import io
import re
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaPrivacyRequest(models.Model):
    _name = 'vuma.privacy.request'
    _description = 'POPIA Data Subject Request'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'received_date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    partner_id = fields.Many2one(
        'res.partner', string='Data Subject', required=True)
    request_type = fields.Selection(
        [('access', 'Access / Portability'), ('correction', 'Correction'),
         ('deletion', 'Deletion / Erasure'), ('objection', 'Objection'),
         ('restriction', 'Restriction of Processing')],
        string='Request Type', required=True, default='access')
    received_date = fields.Date(
        string='Received On', default=fields.Date.context_today, required=True)
    due_date = fields.Date(string='Due By', compute='_compute_due_date', store=True)
    identity_verified = fields.Boolean(string='Identity Verified')
    description = fields.Text(string='Request Detail')
    response_notes = fields.Text(string='Response / Outcome')
    state = fields.Selection(
        [('draft', 'Draft'), ('in_progress', 'In Progress'),
         ('completed', 'Completed'), ('rejected', 'Rejected')],
        string='Status', default='draft', required=True, tracking=True)
    completed_date = fields.Date(string='Completed On', readonly=True)
    processed_by_id = fields.Many2one('res.users', string='Processed By', readonly=True)
    export_file = fields.Binary(string='Data Export', attachment=True, readonly=True)
    export_filename = fields.Char(string='Export File Name', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.privacy.request') or _('New')
        return super().create(vals_list)

    @api.depends('received_date')
    def _compute_due_date(self):
        for request in self:
            request.due_date = request.received_date + timedelta(days=30)

    def action_start(self):
        for request in self:
            if not request.identity_verified:
                raise UserError(_('Verify the data subject identity first.'))
            request.state = 'in_progress'
        return True

    def _build_export(self):
        self.ensure_one()
        partner = self.partner_id
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(['Section', 'Field', 'Value'])
        writer.writerow(['Subject', 'Name', partner.name or ''])
        writer.writerow(['Subject', 'Email', partner.email or ''])
        writer.writerow(['Subject', 'Phone', partner.phone or ''])
        writer.writerow(['Subject', 'VAT', partner.vat or ''])
        writer.writerow(['Subject', 'Address', partner.contact_address or ''])
        invoices = self.env['account.move'].search([
            ('partner_id', '=', partner.id),
            ('move_type', 'in', ('out_invoice', 'out_refund', 'in_invoice')),
        ])
        for move in invoices:
            writer.writerow([
                'Document', move.name, '%s %s %s' % (
                    move.invoice_date or '', move.amount_total, move.state)])
        payments = self.env['account.payment'].search([
            ('partner_id', '=', partner.id)])
        for payment in payments:
            writer.writerow([
                'Payment', payment.name, '%s %s' % (payment.date, payment.amount)])
        pickings = self.env['stock.picking'].search([
            ('partner_id', '=', partner.id)])
        for picking in pickings:
            writer.writerow([
                'Delivery', picking.name, '%s %s' % (
                    picking.date_done or '', picking.state)])
        content = stream.getvalue()
        filename = 'privacy-export-%s-%s.csv' % (
            partner.id, self.name.replace('/', '-'))
        self.write({
            'export_file': base64.b64encode(content.encode('utf-8')).decode('utf-8'),
            'export_filename': filename,
        })
        return content

    def action_generate_export(self):
        for request in self:
            request._build_export()
        return True

    def action_anonymise(self):
        for request in self:
            if request.request_type != 'deletion':
                raise UserError(_('Anonymisation is only for deletion requests.'))
            if not request.identity_verified:
                raise UserError(_('Verify the data subject identity first.'))
            partner = request.partner_id
            partner.write({
                'name': 'REDACTED-%s' % partner.id,
                'email': False,
                'phone': False,
                'street': False,
                'street2': False,
                'city': False,
                'zip': False,
                'vat': False,
                'comment': False,
                'vuma_anonymised': True,
            })
            request.write({
                'state': 'completed',
                'response_notes': _(
                    'Personal identifiers anonymised on %s; financial records '
                    'retained for statutory retention.',
                    fields.Date.context_today(request)),
                'completed_date': fields.Date.context_today(request),
                'processed_by_id': self.env.user.id,
            })
            self.env['vuma.audit.log'].log(
                request, 'override', note='Data subject anonymised')
        return True

    def action_complete(self):
        for request in self:
            if request.request_type == 'access' and not request.export_file:
                request._build_export()
            request.write({
                'state': 'completed',
                'completed_date': fields.Date.context_today(request),
                'processed_by_id': self.env.user.id,
            })
        return True

    def action_reject(self):
        self.write({'state': 'rejected'})


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_anonymised = fields.Boolean(string='Anonymised', readonly=True)


class VumaProcessingActivity(models.Model):
    _name = 'vuma.data.processing.activity'
    _description = 'POPIA Processing Activity / Data Map'
    _inherit = ['mail.thread']
    _order = 'name'

    name = fields.Char(string='Processing Activity', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    purpose = fields.Text(string='Purpose of Processing')
    legal_basis = fields.Selection(
        [('contract', 'Contract'), ('legal', 'Legal Obligation'),
         ('legitimate', 'Legitimate Interest'), ('consent', 'Consent'),
         ('vital', 'Vital Interest'), ('public', 'Public Interest')],
        string='Legal Basis', required=True, default='contract')
    data_categories = fields.Text(string='Personal Data Categories')
    data_subjects = fields.Char(string='Data Subjects')
    recipients = fields.Text(string='Recipients / Operators')
    retention_period = fields.Char(string='Retention Period')
    security_measures = fields.Text(string='Security Measures')
    owner_id = fields.Many2one('res.users', string='Information Owner')
    active = fields.Boolean(default=True)


class VumaDataQualityIssue(models.Model):
    _name = 'vuma.data.quality.issue'
    _description = 'Data Quality Issue'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Issue', required=True)
    company_id = fields.Many2one('res.company', string='Company')
    issue_type = fields.Selection(
        [('duplicate_partner', 'Duplicate Partner'),
         ('duplicate_product', 'Duplicate Product'),
         ('missing_vat', 'Missing Customer VAT'),
         ('missing_hs_code', 'Missing HS Code')],
        string='Type', required=True, default='duplicate_partner')
    record_key = fields.Char(string='Key')
    detail = fields.Text(string='Detail')
    date = fields.Date(
        string='Detected On', default=fields.Date.context_today, required=True)
    state = fields.Selection(
        [('open', 'Open'), ('resolved', 'Resolved'), ('ignored', 'Ignored')],
        string='Status', default='open', required=True)
    merge_request_ids = fields.One2many(
        'vuma.partner.merge.request', 'issue_id', string='Merge Requests')

    def action_ignore(self):
        self.write({'state': 'ignored'})
        return True

    def action_resolve(self):
        self.write({'state': 'resolved'})
        return True

    @api.model
    def _cron_scan_data_quality(self):
        Issue = self.env
        created = 0
        # Duplicate partners by VAT / email / normalised name.
        checks = [
            ('vat', 'duplicate_partner', 'Duplicate VAT'),
            ('email', 'duplicate_partner', 'Duplicate Email'),
            ('name', 'duplicate_partner', 'Duplicate Name'),
        ]
        for field_name, issue_type, label in checks:
            partners = self.env['res.partner'].search([(field_name, '!=', False)])
            groups = {}
            for partner in partners:
                value = (partner[field_name] or '').strip().lower()
                if not value:
                    continue
                if field_name == 'name':
                    value = re.sub(r'[^a-z0-9]', '', value)
                    if len(value) < 4:
                        continue
                groups.setdefault(value, []).append(partner)
            for value, group in groups.items():
                if len(group) < 2:
                    continue
                key = '%s:%s' % (field_name, value)
                if self.search_count([('record_key', '=', key), ('state', '=', 'open')]):
                    continue
                self.create({
                    'name': '%s: %s' % (label, value),
                    'company_id': group[0].company_id.id or False,
                    'issue_type': issue_type,
                    'record_key': key,
                    'detail': 'Partners: %s' % ', '.join(
                        '%s (#%s)' % (p.name, p.id) for p in group),
                })
                created += 1
        products = self.env['product.product'].search([('barcode', '!=', False)])
        groups = {}
        for product in products:
            groups.setdefault((product.barcode or '').strip(), []).append(product)
        for barcode, group in groups.items():
            if len(group) < 2 or not barcode:
                continue
            key = 'barcode:%s' % barcode
            if self.search_count([('record_key', '=', key), ('state', '=', 'open')]):
                continue
            self.create({
                'name': 'Duplicate Barcode: %s' % barcode,
                'issue_type': 'duplicate_product',
                'record_key': key,
                'detail': 'Products: %s' % ', '.join(
                    '%s (#%s)' % (p.name, p.id) for p in group),
            })
            created += 1
        return created


class VumaPartnerMergeRequest(models.Model):
    _name = 'vuma.partner.merge.request'
    _description = 'Partner Merge Request'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(string='Reason', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    issue_id = fields.Many2one('vuma.data.quality.issue', string='Data Quality Issue')
    source_partner_id = fields.Many2one(
        'res.partner', string='Merge Away (Source)',
        ondelete='set null')
    target_partner_id = fields.Many2one(
        'res.partner', string='Keep (Target)', required=True)
    source_name = fields.Char(string='Source Name Before Merge', readonly=True)
    date = fields.Date(string='Requested On', default=fields.Date.context_today)
    requested_by_id = fields.Many2one(
        'res.users', string='Requested By', default=lambda self: self.env.user)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('approved', 'Approved'),
         ('completed', 'Completed'), ('rejected', 'Rejected')],
        string='Status', default='draft', required=True, tracking=True)

    def action_approve(self):
        for request in self:
            if request.source_partner_id == request.target_partner_id:
                raise UserError(_('Source and target partners must differ.'))
            request.write({
                'state': 'approved',
                'approved_by_id': self.env.user.id,
                'source_name': request.source_partner_id.name,
            })
        return True

    def action_reject(self):
        self.write({'state': 'rejected'})
        return True

    def action_apply_merge(self):
        Wizard = self.env['base.partner.merge.automatic.wizard']
        for request in self:
            if request.state != 'approved':
                raise UserError(_('Approve the merge request first.'))
            source = request.source_partner_id
            target = request.target_partner_id
            if source and target:
                wizard = Wizard.create({
                    'dst_partner_id': target.id,
                    'partner_ids': [Command.set([source.id, target.id])],
                })
                wizard._merge([source.id, target.id], dst_partner=target, extra_checks=False)
            request.write({'state': 'completed'})
            self.env['vuma.audit.log'].log(
                request, 'override', note='Partners merged')
        return True
