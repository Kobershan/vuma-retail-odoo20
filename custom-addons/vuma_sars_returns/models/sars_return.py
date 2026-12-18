# -*- coding: utf-8 -*-
"""SARS filing register: VAT201, EMP201, EMP501, IRP6, ITR14 and CIPC."""
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError


RETURN_TYPES = [
    ('vat201', 'VAT201 - VAT Return'),
    ('emp201', 'EMP201 - Monthly Employer Declaration'),
    ('emp501', 'EMP501 - Employer Reconciliation'),
    ('irp6', 'IRP6 - Provisional Tax'),
    ('itr14', 'ITR14 - Company Income Tax'),
    ('cipc', 'CIPC - Annual Return'),
    ('other', 'Other SARS / Statutory Return'),
]


class VumaSarsReturn(models.Model):
    _name = 'vuma.sars.return'
    _description = 'SARS Return / Statutory Filing'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'due_date asc, id desc'
    _vuma_audit_fields = ('state', 'amount_due', 'sars_reference')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    return_type = fields.Selection(
        RETURN_TYPES, string='Return Type', required=True, index=True,
        tracking=True)
    period_label = fields.Char(
        string='Period', required=True,
        help='For example: 2026-03, Jan-Feb 2026, 2026 year of assessment.')
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    due_date = fields.Date(string='Due Date', required=True, index=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('prepared', 'Prepared'),
         ('reviewed', 'Reviewed'), ('filed', 'Filed'),
         ('paid', 'Paid'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True, index=True)
    tax_period_id = fields.Many2one(
        'vuma.tax.period', string='VAT Period', index=True,
        domain="[('company_id', '=', company_id)]")
    tax_period_net = fields.Monetary(
        related='tax_period_id.net_due', string='VAT Period Net Due',
        readonly=True, currency_field='currency_id')
    tax_period_state = fields.Selection(
        [('draft', 'Draft'), ('prepared', 'Prepared'),
         ('reviewed', 'Reviewed'), ('submitted', 'Submitted')],
        related='tax_period_id.state', string='VAT Period Status', readonly=True)

    # VAT201 boxes
    vat_standard_supplies = fields.Monetary(
        string='[1] Standard Rated Supplies', currency_field='currency_id')
    vat_zero_supplies = fields.Monetary(
        string='[2] Zero Rated Supplies', currency_field='currency_id')
    vat_zero_exports = fields.Monetary(
        string='[2A] Zero Rated Exports', currency_field='currency_id',
        help='Subset of box 2, shown separately on the VAT201.')
    vat_exempt_supplies = fields.Monetary(
        string='[3] Exempt Supplies', currency_field='currency_id')
    vat_total_supplies = fields.Monetary(
        string='[4] Total Supplies', currency_field='currency_id',
        compute='_compute_vat_totals', store=True)
    vat_output_tax = fields.Monetary(
        string='[5] Output VAT', currency_field='currency_id')
    vat_input_capital = fields.Monetary(
        string='[6] Input VAT - Capital Goods', currency_field='currency_id')
    vat_input_other = fields.Monetary(
        string='[7] Input VAT - Other Goods', currency_field='currency_id')
    vat_input_services = fields.Monetary(
        string='[8] Input VAT - Services', currency_field='currency_id')
    vat_total_input = fields.Monetary(
        string='[9] Total Input VAT', currency_field='currency_id',
        compute='_compute_vat_totals', store=True)
    vat_net = fields.Monetary(
        string='[10] VAT Payable / Refundable', currency_field='currency_id',
        compute='_compute_vat_totals', store=True,
        help='Positive is payable to SARS, negative is a refund due to Vuma.')
    vat_credit_brought_forward = fields.Monetary(
        string='[11] Credit Brought Forward', currency_field='currency_id')

    # EMP201 / EMP501 payroll fields
    paye_amount = fields.Monetary(
        string='PAYE', currency_field='currency_id')
    uif_amount = fields.Monetary(
        string='UIF', currency_field='currency_id')
    sdl_amount = fields.Monetary(
        string='SDL', currency_field='currency_id')
    employee_count = fields.Integer(string='Employees Declared')
    gross_payroll = fields.Monetary(
        string='Gross Payroll', currency_field='currency_id')

    # IRP6 / ITR14 / CIPC fields
    taxable_income = fields.Monetary(
        string='Taxable Income', currency_field='currency_id')
    estimated_tax = fields.Monetary(
        string='Estimated Tax', currency_field='currency_id')
    tax_credits = fields.Monetary(
        string='Tax Credits / Prepaid', currency_field='currency_id')
    turnover = fields.Monetary(
        string='Annual Turnover', currency_field='currency_id')
    other_amount = fields.Monetary(
        string='Amount Due', currency_field='currency_id')

    amount_due = fields.Monetary(
        string='Amount Due to SARS', compute='_compute_amount_due', store=True,
        currency_field='currency_id')
    penalty_amount = fields.Monetary(
        string='Penalty', currency_field='currency_id')
    interest_amount = fields.Monetary(
        string='Interest', currency_field='currency_id')
    amount_paid = fields.Monetary(
        string='Amount Paid', currency_field='currency_id')
    balance_due = fields.Monetary(
        string='Balance Still Due', compute='_compute_amount_due', store=True,
        currency_field='currency_id')

    prepared_by_id = fields.Many2one(
        'res.users', string='Prepared By', readonly=True, copy=False)
    prepared_date = fields.Datetime(string='Prepared On', readonly=True, copy=False)
    reviewed_by_id = fields.Many2one(
        'res.users', string='Reviewed By', readonly=True, copy=False)
    reviewed_date = fields.Datetime(string='Reviewed On', readonly=True, copy=False)
    filed_by_id = fields.Many2one(
        'res.users', string='Filed By', readonly=True, copy=False)
    filed_date = fields.Datetime(string='Filed On', readonly=True, copy=False)
    filing_channel = fields.Selection(
        [('efiling', 'SARS eFiling'), ('branch', 'SARS Branch'),
         ('post', 'Registered Post'), ('tax_practitioner', 'Tax Practitioner')],
        string='Filing Channel', default='efiling')
    sars_reference = fields.Char(
        string='SARS Reference / Case Number', copy=False,
        help='The acknowledgement or case number from SARS after filing.')
    payment_reference = fields.Char(string='Payment Reference', copy=False)
    payment_date = fields.Date(string='Payment Date', copy=False)
    evidence_ids = fields.Many2many(
        'ir.attachment', 'vuma_sars_return_evidence_rel', 'return_id',
        'attachment_id', string='Filing Evidence',
        help='SARS acknowledgement, submission receipt or payment proof.')
    notes = fields.Text(string='Notes / Working Papers')
    is_overdue = fields.Boolean(compute='_compute_deadline')
    days_to_due = fields.Integer(compute='_compute_deadline')

    @api.depends('vat_standard_supplies', 'vat_zero_supplies',
                 'vat_exempt_supplies', 'vat_output_tax',
                 'vat_input_capital', 'vat_input_other', 'vat_input_services',
                 'vat_credit_brought_forward')
    def _compute_vat_totals(self):
        for record in self:
            record.vat_total_supplies = (
                record.vat_standard_supplies + record.vat_zero_supplies
                + record.vat_exempt_supplies)
            record.vat_total_input = (
                record.vat_input_capital + record.vat_input_other
                + record.vat_input_services)
            record.vat_net = (
                record.vat_output_tax - record.vat_total_input
                - record.vat_credit_brought_forward)

    @api.depends('return_type', 'vat_net', 'paye_amount', 'uif_amount',
                 'sdl_amount', 'estimated_tax', 'tax_credits', 'other_amount',
                 'penalty_amount', 'interest_amount', 'amount_paid')
    def _compute_amount_due(self):
        for record in self:
            if record.return_type == 'vat201':
                due = record.vat_net
            elif record.return_type in ('emp201', 'emp501'):
                due = record.paye_amount + record.uif_amount + record.sdl_amount
            elif record.return_type in ('irp6', 'itr14'):
                due = record.estimated_tax - record.tax_credits
            else:
                due = record.other_amount
            record.amount_due = due
            record.balance_due = (
                max(due, 0.0) + record.penalty_amount + record.interest_amount
                - record.amount_paid)

    @api.depends('due_date', 'state')
    def _compute_deadline(self):
        today = fields.Date.context_today(self)
        for record in self:
            record.is_overdue = bool(
                record.due_date and record.due_date < today
                and record.state not in ('filed', 'paid', 'cancelled'))
            record.days_to_due = (
                (record.due_date - today).days if record.due_date else 0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.sars.return') or _('New')
        return super().create(vals_list)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for record in self:
            if record.date_from and record.date_to \
                    and record.date_to < record.date_from:
                raise UserError(_('The period end date cannot be before the start date.'))

    def _check_finance(self, message):
        user = self.env.user
        if not (user.has_group('vuma_retail_ops.group_vuma_finance_manager')
                or user.has_group('vuma_retail_ops.group_vuma_owner')
                or user.has_group('base.group_system')):
            raise AccessError(_(message))

    # ----------------------------------------------------------- VAT201
    def action_compute_vat(self):
        self._check_finance('VAT returns are prepared by finance or the owner.')
        for record in self:
            if record.return_type != 'vat201':
                raise UserError(_('VAT computation is only for VAT201 returns.'))
            if record.state not in ('draft', 'prepared'):
                raise UserError(_('Only a draft or prepared VAT201 can be recomputed.'))
            company = record.company_id
            sales = self.env['account.move.line'].search([
                ('move_id.company_id', '=', company.id),
                ('move_id.state', '=', 'posted'),
                ('move_id.move_type', 'in', ('out_invoice', 'out_refund')),
                ('move_id.invoice_date', '>=', record.date_from),
                ('move_id.invoice_date', '<=', record.date_to),
                ('display_type', '=', 'product'),
            ])
            standard = zero = exports = exempt = 0.0
            for line in sales:
                base = -line.balance
                treatment = line.product_id.product_tmpl_id.vuma_vat_treatment \
                    if line.product_id else 'standard'
                if treatment == 'zero_rated_export':
                    zero += base
                    exports += base
                elif treatment == 'zero_rated':
                    zero += base
                elif treatment == 'exempt':
                    exempt += base
                else:
                    standard += base
            tax_lines = self.env['account.move.line'].search([
                ('move_id.company_id', '=', company.id),
                ('move_id.state', '=', 'posted'),
                ('move_id.move_type', 'in', ('out_invoice', 'out_refund',
                                             'in_invoice', 'in_refund')),
                ('move_id.invoice_date', '>=', record.date_from),
                ('move_id.invoice_date', '<=', record.date_to),
                ('tax_line_id', '!=', False),
            ])
            output = 0.0
            input_total = 0.0
            input_services = 0.0
            for line in tax_lines:
                move_type = line.move_id.move_type
                if move_type in ('out_invoice', 'out_refund'):
                    output += -line.balance
                else:
                    input_total += line.balance
                    products = line.move_id.invoice_line_ids.mapped('product_id')
                    if products and all(p.type == 'service' for p in products):
                        input_services += line.balance
            input_services = min(input_services, input_total) if input_total >= 0 \
                else max(input_services, input_total)
            input_other = input_total - input_services
            record.write({
                'vat_standard_supplies': standard,
                'vat_zero_supplies': zero,
                'vat_zero_exports': exports,
                'vat_exempt_supplies': exempt,
                'vat_output_tax': output,
                'vat_input_capital': 0.0,
                'vat_input_other': input_other,
                'vat_input_services': input_services,
            })
            record.message_post(body=_(
                'VAT201 calculated from the posted ledger for %(from)s to %(to)s.',
                **{'from': record.date_from, 'to': record.date_to}))
            if record.tax_period_id:
                record.tax_period_id.action_compute()
        return True

    def action_compute(self):
        for record in self:
            if record.return_type == 'vat201':
                record.action_compute_vat()
        return True

    # ---------------------------------------------------------- workflow
    def action_prepare(self):
        self._check_finance('SARS returns are prepared by finance or the owner.')
        for record in self:
            if record.state != 'draft':
                raise UserError(_('Only a draft return can be prepared.'))
            if record.return_type == 'vat201' and not (
                    record.vat_output_tax or record.vat_total_input
                    or record.vat_total_supplies):
                record.action_compute_vat()
            if record.return_type in ('emp201', 'emp501') \
                    and not (record.paye_amount or record.uif_amount
                             or record.sdl_amount):
                raise UserError(_(
                    'Capture the PAYE, UIF and SDL amounts before preparing '
                    'the employer return.'))
            if record.return_type in ('irp6', 'itr14') \
                    and not (record.taxable_income or record.estimated_tax):
                raise UserError(_(
                    'Capture the taxable income and estimated tax before preparing.'))
            record.write({
                'state': 'prepared',
                'prepared_by_id': self.env.user.id,
                'prepared_date': fields.Datetime.now(),
            })
            self.env['vuma.audit.log'].log(record, 'approve', note='SARS return prepared')
        return True

    def action_review(self):
        self._check_finance('SARS returns are reviewed by finance or the owner.')
        for record in self:
            if record.state != 'prepared':
                raise UserError(_('Only a prepared return can be reviewed.'))
            if record.prepared_by_id == self.env.user:
                raise UserError(_(
                    'The person who prepared the return cannot review it.'))
            record.write({
                'state': 'reviewed',
                'reviewed_by_id': self.env.user.id,
                'reviewed_date': fields.Datetime.now(),
            })
            self.env['vuma.audit.log'].log(record, 'approve', note='SARS return reviewed')
        return True

    def action_file(self):
        self._check_finance('SARS returns are filed by finance or the owner.')
        for record in self:
            if record.state != 'reviewed':
                raise UserError(_('Review the return before marking it filed.'))
            if not (record.sars_reference or '').strip():
                raise UserError(_(
                    'Enter the SARS acknowledgement / case number before marking '
                    'the return as filed.'))
            if record.filed_date:
                record.write({
                    'state': 'filed',
                    'filed_by_id': self.env.user.id,
                })
            else:
                record.write({
                    'state': 'filed',
                    'filed_by_id': self.env.user.id,
                    'filed_date': fields.Datetime.now(),
                })
            self.env['vuma.audit.log'].log(
                record, 'post', note='SARS return filed: %s' % record.sars_reference)
        return True

    def action_mark_paid(self):
        self._check_finance('SARS payments are confirmed by finance or the owner.')
        for record in self:
            if record.state != 'filed':
                raise UserError(_('File the return before recording payment.'))
            if not record.payment_date:
                record.payment_date = fields.Date.context_today(record)
            record.state = 'paid'
            record.message_post(body=_('Payment recorded on %s.', record.payment_date))
        return True

    def action_cancel(self):
        self._check_finance('SARS returns are cancelled by finance or the owner.')
        for record in self:
            if record.state in ('filed', 'paid'):
                raise UserError(_('A filed or paid return cannot be cancelled.'))
            record.state = 'cancelled'
        return True

    # ------------------------------------------------------------- output
    def action_print(self):
        self.ensure_one()
        return self.env.ref(
            'vuma_sars_returns.action_report_sars_return').report_action(self)

    def action_export(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/vuma/sars/export/%s' % self.id,
            'target': 'new',
        }

    def action_open_tax_period(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vuma.tax.period',
            'view_mode': 'form',
            'res_id': self.tax_period_id.id,
        }

    def action_create_tax_period(self):
        self.ensure_one()
        if self.return_type != 'vat201':
            raise UserError(_('A VAT period only applies to a VAT201 return.'))
        if not self.tax_period_id:
            self.tax_period_id = self.env['vuma.tax.period'].create({
                'company_id': self.company_id.id,
                'date_from': self.date_from,
                'date_to': self.date_to,
                'name': 'VAT %s' % self.period_label,
            })
            self.tax_period_id.action_compute()
            if self.vat_output_tax or self.vat_total_input:
                self.action_compute_vat()
        return self.action_open_tax_period()


class VumaTaxPeriodSars(models.Model):
    _inherit = 'vuma.tax.period'

    sars_return_ids = fields.One2many(
        'vuma.sars.return', 'tax_period_id', string='SARS Returns')

    def action_create_sars_return(self):
        self.ensure_one()
        existing = self.sars_return_ids.filtered(
            lambda r: r.return_type == 'vat201'
            and r.state not in ('cancelled',)).filtered(lambda r: r)[:1]
        if existing:
            record = existing
        else:
            record = self.env['vuma.sars.return'].create({
                'company_id': self.company_id.id,
                'return_type': 'vat201',
                'period_label': self.name,
                'date_from': self.date_from,
                'date_to': self.date_to,
                'due_date': self.date_to + timedelta(days=30),
                'tax_period_id': self.id,
            })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vuma.sars.return',
            'view_mode': 'form',
            'res_id': record.id,
        }


class VumaSarsConfig(models.Model):
    _name = 'vuma.sars.config'
    _description = 'SARS External Interface Configuration'
    _inherit = ['mail.thread']

    name = fields.Char(string='Configuration Name', required=True, default='SARS eFiling API')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    active = fields.Boolean(default=True)
    environment = fields.Selection(
        [('sandbox', 'SARS Test / Sandbox'), ('production', 'SARS Production')],
        string='Environment', default='sandbox', required=True)
    base_url = fields.Char(
        string='Base URL', required=True,
        help='The service base URL supplied by SARS ICC, for example '
             'https://api.sars.gov.za/... (no trailing slash needed).')
    submit_path = fields.Char(
        string='Submit Path', required=True, default='/returns/{return_type}/submit',
        help='Path appended to the base URL. Supports {return_type} and {return_id}.')
    auth_type = fields.Selection(
        [('none', 'No Authentication (mTLS only)'),
         ('bearer', 'Bearer Token'),
         ('basic', 'Basic Authentication'),
         ('api_key', 'API Key Header'),
         ('oauth2', 'OAuth2 Client Credentials')],
        string='Authentication', default='oauth2', required=True)
    token = fields.Char(string='Bearer Token')
    username = fields.Char(string='Username')
    password = fields.Char(string='Password')
    api_key_header = fields.Char(string='API Key Header', default='X-API-Key')
    api_key = fields.Char(string='API Key')
    token_url = fields.Char(string='OAuth2 Token URL')
    client_id = fields.Char(string='OAuth2 Client ID')
    client_secret = fields.Char(string='OAuth2 Client Secret')
    scope = fields.Char(string='OAuth2 Scope')
    extra_headers = fields.Text(
        string='Extra Headers (JSON)',
        help='Optional JSON object of additional headers required by SARS.')
    timeout = fields.Integer(string='Timeout (seconds)', default=60)
    verify_ssl = fields.Boolean(string='Verify TLS Certificate', default=True)
    tls_certificate = fields.Binary(
        string='Client Certificate (mTLS)', attachment=True,
        help='Optional PEM/P12 client certificate for mutual TLS.')
    tls_certificate_filename = fields.Char(string='Certificate Filename')
    tls_certificate_password = fields.Char(string='Certificate Password')
    request_template = fields.Text(
        string='Request Body Template', required=True,
        default='{{ payload_json }}',
        help='Jinja2 template rendered to the request body. Available: '
             'record, payload (dict), payload_json (JSON string).')
    content_type = fields.Char(string='Content Type', default='application/json')
    response_reference_path = fields.Char(
        string='Response Reference Path',
        help='Optional dotted path to the SARS acknowledgement/reference in the '
             'JSON response, e.g. acknowledgement.reference. Leave blank to '
             'search common reference fields automatically.')
    last_test_result = fields.Char(string='Last Test Result', readonly=True)

    def _headers(self):
        self.ensure_one()
        import json as _json
        headers = {
            'Accept': 'application/json',
            'Content-Type': self.content_type or 'application/json',
        }
        if self.extra_headers:
            try:
                extra = _json.loads(self.extra_headers)
                if isinstance(extra, dict):
                    headers.update({str(k): str(v) for k, v in extra.items()})
            except ValueError:
                raise UserError(_('Extra Headers must be a valid JSON object.'))
        if self.auth_type == 'bearer':
            if not self.token:
                raise UserError(_('Enter the bearer token for SARS authentication.'))
            headers['Authorization'] = 'Bearer %s' % self.token
        elif self.auth_type == 'basic':
            import base64
            raw = ('%s:%s' % (self.username or '', self.password or '')).encode()
            headers['Authorization'] = 'Basic %s' % base64.b64encode(raw).decode()
        elif self.auth_type == 'api_key':
            if not self.api_key:
                raise UserError(_('Enter the API key for SARS authentication.'))
            headers[self.api_key_header or 'X-API-Key'] = self.api_key
        elif self.auth_type == 'oauth2':
            import requests
            if not (self.token_url and self.client_id and self.client_secret):
                raise UserError(_(
                    'Enter the OAuth2 token URL, client ID and client secret.'))
            data = {
                'grant_type': 'client_credentials',
                'client_id': self.client_id,
                'client_secret': self.client_secret,
            }
            if self.scope:
                data['scope'] = self.scope
            try:
                response = requests.post(
                    self.token_url, data=data, timeout=self.timeout or 60,
                    verify=self.verify_ssl)
                response.raise_for_status()
                token = response.json().get('access_token')
            except Exception as exc:
                raise UserError(_('Could not obtain SARS access token: %s', exc))
            if not token:
                raise UserError(_('The OAuth2 token response did not contain an access_token.'))
            headers['Authorization'] = 'Bearer %s' % token
        return headers

    def _request_kwargs(self):
        self.ensure_one()
        kwargs = {'timeout': self.timeout or 60, 'verify': self.verify_ssl}
        if self.tls_certificate:
            try:
                import base64
                import os
                import tempfile
                raw = base64.b64decode(self.tls_certificate)
                suffix = '.p12' if (self.tls_certificate_filename or '').lower().endswith('.p12') else '.pem'
                handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                handle.write(raw)
                handle.close()
                cert = (handle.name, self.tls_certificate_password or None)
                kwargs['cert'] = cert
            except Exception as exc:
                raise UserError(_('Could not load the client TLS certificate: %s', exc))
        return kwargs

    def action_test_connection(self):
        self.ensure_one()
        import requests
        try:
            headers = self._headers()
            response = requests.get(
                self.base_url.rstrip('/') + '/health', headers=headers,
                **self._request_kwargs())
            self.last_test_result = 'HTTP %s' % response.status_code
        except UserError as exc:
            self.last_test_result = str(exc)
        except Exception as exc:
            self.last_test_result = 'Connection failed: %s' % exc
        return True


class VumaSarsSubmission(models.Model):
    _name = 'vuma.sars.submission'
    _description = 'SARS API Submission Attempt'
    _order = 'create_date desc, id desc'

    return_id = fields.Many2one(
        'vuma.sars.return', string='SARS Return', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='return_id.company_id', store=True, readonly=True)
    config_id = fields.Many2one('vuma.sars.config', string='Configuration')
    user_id = fields.Many2one(
        'res.users', string='Submitted By', default=lambda self: self.env.user)
    state = fields.Selection(
        [('success', 'Accepted by SARS'), ('failed', 'Failed')],
        string='Result', required=True, index=True)
    request_url = fields.Char(string='Endpoint')
    request_body = fields.Text(string='Request Body')
    response_code = fields.Integer(string='HTTP Status')
    response_body = fields.Text(string='Response Body')
    sars_reference = fields.Char(string='SARS Reference')
    error_message = fields.Text(string='Error')
    duration_ms = fields.Integer(string='Duration (ms)')
    attempt_number = fields.Integer(string='Attempt')


class VumaSarsReturnSubmit(models.Model):
    _inherit = 'vuma.sars.return'

    submission_ids = fields.One2many(
        'vuma.sars.submission', 'return_id', string='Submission Attempts')
    last_submission_state = fields.Selection(
        [('success', 'Accepted'), ('failed', 'Failed')],
        string='Last Submission', compute='_compute_last_submission')
    submission_count = fields.Integer(compute='_compute_last_submission')

    @api.depends('submission_ids.state')
    def _compute_last_submission(self):
        for record in self:
            last = record.submission_ids[:1]
            record.last_submission_state = last.state if last else False
            record.submission_count = len(record.submission_ids)

    def _sars_config(self):
        self.ensure_one()
        return self.env['vuma.sars.config'].search([
            ('company_id', '=', self.company_id.id),
            ('active', '=', True),
        ], order='environment desc, id desc', limit=1)

    def _sars_payload_dict(self):
        self.ensure_one()
        company = self.company_id
        data = {
            'returnType': self.return_type,
            'returnTypeDescription': dict(
                self._fields['return_type'].selection).get(self.return_type),
            'reference': self.name,
            'taxReference': company.vat or company.partner_id.vat or '',
            'companyName': company.name,
            'period': self.period_label,
            'periodFrom': fields.Date.to_string(self.date_from),
            'periodTo': fields.Date.to_string(self.date_to),
            'dueDate': fields.Date.to_string(self.due_date),
            'amountDue': self.amount_due,
            'currency': self.currency_id.name,
        }
        if self.return_type == 'vat201':
            data['vat201'] = {
                'box1StandardSupplies': self.vat_standard_supplies,
                'box2ZeroSupplies': self.vat_zero_supplies,
                'box2AZeroExports': self.vat_zero_exports,
                'box3ExemptSupplies': self.vat_exempt_supplies,
                'box4TotalSupplies': self.vat_total_supplies,
                'box5OutputVat': self.vat_output_tax,
                'box6InputCapital': self.vat_input_capital,
                'box7InputOther': self.vat_input_other,
                'box8InputServices': self.vat_input_services,
                'box9TotalInput': self.vat_total_input,
                'box10PayableRefundable': self.vat_net,
                'box11CreditBroughtForward': self.vat_credit_brought_forward,
            }
        elif self.return_type in ('emp201', 'emp501'):
            data['payroll'] = {
                'paye': self.paye_amount,
                'uif': self.uif_amount,
                'sdl': self.sdl_amount,
                'grossPayroll': self.gross_payroll,
                'employees': self.employee_count,
            }
        else:
            data['tax'] = {
                'taxableIncome': self.taxable_income,
                'estimatedTax': self.estimated_tax,
                'taxCredits': self.tax_credits,
                'turnover': self.turnover,
                'otherAmount': self.other_amount,
            }
        return data

    def _extract_sars_reference(self, config, response_body):
        import json as _json
        if not response_body:
            return False
        try:
            data = _json.loads(response_body)
        except ValueError:
            return False
        if config.response_reference_path:
            current = data
            for part in config.response_reference_path.split('.'):
                if isinstance(current, dict):
                    current = current.get(part)
                else:
                    current = None
                    break
            return str(current) if current else False

        def find(value, keys):
            if isinstance(value, dict):
                for key in keys:
                    if value.get(key):
                        return str(value.get(key))
                for child in value.values():
                    found = find(child, keys)
                    if found:
                        return found
            elif isinstance(value, list):
                for child in value:
                    found = find(child, keys)
                    if found:
                        return found
            return False
        return find(data, ('acknowledgementNumber', 'acknowledgementReference',
                           'reference', 'caseNumber', 'receiptNumber'))

    def action_submit_to_sars(self):
        import json as _json
        import time
        from jinja2 import Environment
        import requests
        self._check_finance('SARS returns are submitted by finance or the owner.')
        for record in self:
            if record.state != 'reviewed':
                raise UserError(_('Review the return before submitting it to SARS.'))
            config = record._sars_config()
            if not config:
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': _('SARS API not configured'),
                        'message': _('Add an active SARS external interface configuration for %s.', record.company_id.name),
                        'type': 'danger', 'sticky': True,
                    },
                }
            payload = record._sars_payload_dict()
            payload_json = _json.dumps(payload, default=str)
            try:
                template = Environment().from_string(config.request_template or '{{ payload_json }}')
                body = template.render(
                    record=record, payload=payload, payload_json=payload_json)
                if not body.strip():
                    body = payload_json
                headers = config._headers()
                path = (config.submit_path or '').format(
                    return_type=record.return_type, return_id=record.id)
                url = config.base_url.rstrip('/') + '/' + path.lstrip('/')
            except Exception as exc:
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': _('SARS submission could not start'),
                        'message': str(exc), 'type': 'danger', 'sticky': True,
                    },
                }
            attempt = len(record.submission_ids) + 1
            started = time.monotonic()
            response = None
            error = ''
            try:
                response = requests.post(
                    url, data=body.encode('utf-8'), headers=headers,
                    **config._request_kwargs())
                duration = int((time.monotonic() - started) * 1000)
                response_text = response.text or ''
                reference = record._extract_sars_reference(config, response_text)
                success = 200 <= response.status_code < 300 and bool(reference)
                if 200 <= response.status_code < 300 and not reference:
                    error = _('SARS accepted the HTTP call but no reference was found in the response. Check the response and the response reference path.')
                elif not success:
                    error = _('SARS rejected the submission (HTTP %s).') % response.status_code
                record.env['vuma.sars.submission'].create({
                    'return_id': record.id,
                    'config_id': config.id,
                    'state': 'success' if success else 'failed',
                    'request_url': url,
                    'request_body': body,
                    'response_code': response.status_code,
                    'response_body': response_text,
                    'sars_reference': reference or False,
                    'error_message': error or False,
                    'duration_ms': duration,
                    'attempt_number': attempt,
                })
                if success:
                    record.write({
                        'state': 'filed',
                        'sars_reference': reference,
                        'filed_by_id': self.env.user.id,
                        'filed_date': fields.Datetime.now(),
                    })
                    record.env['vuma.audit.log'].log(
                        record, 'post',
                        note='Submitted to SARS via API: %s' % reference)
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': _('Submitted to SARS'),
                            'message': _('SARS reference: %s', reference),
                            'type': 'success', 'sticky': True,
                        },
                    }
            except requests.RequestException as exc:
                duration = int((time.monotonic() - started) * 1000)
                error = str(exc)
                record.env['vuma.sars.submission'].create({
                    'return_id': record.id,
                    'config_id': config.id,
                    'state': 'failed',
                    'request_url': url,
                    'request_body': body,
                    'error_message': error,
                    'duration_ms': duration,
                    'attempt_number': attempt,
                })
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('SARS submission failed'),
                    'message': error, 'type': 'danger', 'sticky': True,
                },
            }
        return True

    def action_view_submissions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('SARS Submission Attempts'),
            'res_model': 'vuma.sars.submission',
            'view_mode': 'list,form',
            'domain': [('return_id', '=', self.id)],
        }
