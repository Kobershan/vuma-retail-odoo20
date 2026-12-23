# -*- coding: utf-8 -*-
"""Employment contracts, compliance documents, training and rosters."""
from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


CONTRACT_TYPES = [
    ('permanent', 'Permanent'),
    ('fixed_term', 'Fixed Term'),
    ('temporary', 'Temporary'),
    ('casual', 'Casual'),
]

COMPLIANCE_TYPES = [
    ('pdp', 'Professional Driving Permit (PDP)'),
    ('licence', 'Drivers Licence'),
    ('medical', 'Medical Certificate'),
    ('forklift', 'Forklift Licence'),
    ('work_permit', 'Work Permit'),
    ('visa', 'Visa'),
    ('induction', 'Induction / Safety'),
    ('other', 'Other'),
]


class VumaEmploymentContract(models.Model):
    _name = 'vuma.employment.contract'
    _description = 'Employment Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'start_date desc, id desc'
    _vuma_audit_fields = ('state', 'basic_wage', 'end_date')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True,
        ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    job_title = fields.Char(string='Job Title')
    department_id = fields.Many2one(
        'hr.department', string='Department')
    contract_type = fields.Selection(
        CONTRACT_TYPES, string='Contract Type', required=True,
        default='permanent', tracking=True)
    start_date = fields.Date(
        string='Start Date', required=True,
        default=fields.Date.context_today, tracking=True)
    end_date = fields.Date(string='End Date', tracking=True)
    basic_wage = fields.Monetary(
        string='Basic Wage (monthly)', currency_field='currency_id',
        required=True, tracking=True)
    housing_allowance = fields.Monetary(
        string='Housing Allowance', currency_field='currency_id')
    transport_allowance = fields.Monetary(
        string='Transport Allowance', currency_field='currency_id')
    other_allowance = fields.Monetary(
        string='Other Allowance', currency_field='currency_id')
    total_allowances = fields.Monetary(
        string='Total Allowances', compute='_compute_total_allowances',
        store=True, currency_field='currency_id')
    overtime_rate = fields.Float(
        string='Overtime Rate (per hour)', default=0.0)
    paye_exempt = fields.Boolean(string='PAYE Exempt')
    uif_exempt = fields.Boolean(string='UIF Exempt')
    sdl_exempt = fields.Boolean(string='SDL Exempt')
    annual_leave_days = fields.Float(string='Annual Leave Days', default=21.0)
    tax_number = fields.Char(string='Income Tax Number')
    bank_account = fields.Char(string='Bank Account')
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'), ('ended', 'Ended'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    payslip_ids = fields.One2many(
        'vuma.payslip', 'contract_id', string='Payslips')
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.employment.contract') or _('New')
        return super().create(vals_list)

    @api.depends('housing_allowance', 'transport_allowance', 'other_allowance')
    def _compute_total_allowances(self):
        for contract in self:
            contract.total_allowances = (
                (contract.housing_allowance or 0.0)
                + (contract.transport_allowance or 0.0)
                + (contract.other_allowance or 0.0))

    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for contract in self:
            if contract.end_date and contract.end_date < contract.start_date:
                raise ValidationError(_('Contract end date cannot be before its start date.'))

    @api.constrains('employee_id', 'state')
    def _check_one_active_contract(self):
        for contract in self.filtered(lambda c: c.state == 'active'):
            others = self.search([
                ('id', '!=', contract.id),
                ('employee_id', '=', contract.employee_id.id),
                ('company_id', '=', contract.company_id.id),
                ('state', '=', 'active'),
            ])
            if others:
                raise ValidationError(_(
                    '%s already has an active contract in %s.',
                    contract.employee_id.name, contract.company_id.name))

    def action_activate(self):
        for contract in self:
            if contract.state not in ('draft', 'ended'):
                continue
            contract.state = 'active'
            self.env['vuma.audit.log'].log(contract, 'approve', note='Contract activated')
        return True

    def action_end(self):
        for contract in self:
            contract.write({
                'state': 'ended',
                'end_date': contract.end_date or fields.Date.context_today(contract),
            })
        return True


class VumaEmployeeCompliance(models.Model):
    _name = 'vuma.employee.compliance'
    _description = 'Employee Compliance Document'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'expiry_date asc, id desc'
    _vuma_audit_fields = ('expiry_date', 'state', 'document_number')

    name = fields.Char(string='Document', required=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True,
        ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    doc_type = fields.Selection(
        COMPLIANCE_TYPES, string='Document Type', required=True, default='pdp')
    document_number = fields.Char(string='Number')
    issue_date = fields.Date(string='Issue Date')
    expiry_date = fields.Date(string='Expiry Date', index=True)
    attachment = fields.Binary(string='Copy', attachment=True)
    attachment_name = fields.Char(string='File Name')
    state = fields.Selection(
        [('valid', 'Valid'), ('expiring', 'Expiring Soon'),
         ('expired', 'Expired'), ('missing', 'Missing')],
        string='Status', compute='_compute_state', store=True, index=True)
    last_alert_date = fields.Date(string='Last Alert', readonly=True, copy=False)
    notes = fields.Text(string='Notes')

    @api.depends('expiry_date')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for doc in self:
            if not doc.expiry_date:
                doc.state = 'valid'
            elif doc.expiry_date < today:
                doc.state = 'expired'
            elif doc.expiry_date <= today + relativedelta(days=30):
                doc.state = 'expiring'
            else:
                doc.state = 'valid'

    @api.model
    def _cron_compliance_alerts(self):
        today = fields.Date.context_today(self)
        docs = self.search([
            ('expiry_date', '!=', False),
            ('expiry_date', '<=', today + relativedelta(days=30)),
        ])
        notified = self.browse()
        for doc in docs:
            if doc.last_alert_date == today:
                continue
            doc.message_post(body=_(
                '%(type)s for %(employee)s expires on %(date)s.',
                type=dict(COMPLIANCE_TYPES).get(doc.doc_type, doc.doc_type),
                employee=doc.employee_id.name, date=doc.expiry_date))
            doc.last_alert_date = today
            notified |= doc
        if notified:
            self.env['vuma.notification'].notify(
                notified[:1],
                ['vuma_retail_ops.group_vuma_ops_manager',
                 'vuma_retail_ops.group_vuma_owner'],
                _('Employee compliance documents expiring'),
                _('%(count)s employee document(s) have expired or expire within 30 days.',
                  count=len(notified)))
        return len(notified)


class VumaTrainingRecord(models.Model):
    _name = 'vuma.training.record'
    _description = 'Employee Training Record'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Course', required=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    provider = fields.Char(string='Provider')
    date = fields.Date(
        string='Completed On', required=True, default=fields.Date.context_today)
    score = fields.Float(string='Score (%)')
    expiry_date = fields.Date(string='Valid Until')
    certificate = fields.Binary(string='Certificate', attachment=True)
    certificate_name = fields.Char(string='File Name')
    state = fields.Selection(
        [('planned', 'Planned'), ('completed', 'Completed'),
         ('expired', 'Expired')],
        string='Status', default='completed', required=True)
    notes = fields.Text(string='Notes')

    @api.model
    def _cron_training_expiry(self):
        today = fields.Date.context_today(self)
        self.search([
            ('state', '=', 'completed'),
            ('expiry_date', '!=', False),
            ('expiry_date', '<', today),
        ]).write({'state': 'expired'})
        return True


class VumaEmployeeRecord(models.Model):
    _name = 'vuma.employee.record'
    _description = 'Employee Record (Onboarding / Performance / Disciplinary)'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'record_type')

    name = fields.Char(string='Title', required=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    record_type = fields.Selection(
        [('onboarding', 'Onboarding'), ('performance', 'Performance Review'),
         ('disciplinary', 'Disciplinary'), ('recognition', 'Recognition')],
        string='Type', required=True, default='performance')
    date = fields.Date(
        string='Date', default=fields.Date.context_today, required=True)
    reviewer_id = fields.Many2one(
        'res.users', string='Reviewer', default=lambda self: self.env.user)
    score = fields.Float(string='Score / Rating')
    summary = fields.Text(string='Summary')
    action_plan = fields.Text(string='Action Plan')
    state = fields.Selection(
        [('draft', 'Draft'), ('open', 'Open'), ('closed', 'Closed')],
        string='Status', default='draft', required=True, tracking=True)

    def action_open(self):
        self.write({'state': 'open'})
        return True

    def action_close(self):
        self.write({'state': 'closed'})
        return True


class VumaShiftRoster(models.Model):
    _name = 'vuma.shift.roster'
    _description = 'Shift Roster'
    _inherit = ['mail.thread']
    _order = 'date_from desc, id desc'

    name = fields.Char(string='Roster', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('published', 'Published'), ('done', 'Done')],
        string='Status', default='draft', required=True)
    line_ids = fields.One2many(
        'vuma.shift.roster.line', 'roster_id', string='Shifts', copy=True)
    notes = fields.Text(string='Notes')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for roster in self:
            if roster.date_to < roster.date_from:
                raise ValidationError(_('Roster end date cannot be before start date.'))

    def action_publish(self):
        self.write({'state': 'published'})
        return True


class VumaShiftRosterLine(models.Model):
    _name = 'vuma.shift.roster.line'
    _description = 'Shift Roster Line'
    _order = 'date, employee_id'

    roster_id = fields.Many2one(
        'vuma.shift.roster', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='roster_id.company_id', store=True, readonly=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True)
    date = fields.Date(string='Date', required=True)
    shift = fields.Selection(
        [('morning', 'Morning'), ('afternoon', 'Afternoon'),
         ('night', 'Night'), ('off', 'Off')],
        string='Shift', required=True, default='morning')
    location = fields.Char(string='Location / Route')
    notes = fields.Char(string='Notes')
