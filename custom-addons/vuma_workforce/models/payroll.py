# -*- coding: utf-8 -*-
"""Payroll: periods, payslips, SA PAYE/UIF/SDL and GL posting."""
from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


# 2026 tax year (1 March 2025 - 28 February 2026) annual brackets.
# Thresholds, base tax amounts and the primary rebate are kept here so a new
# tax year is a one-line update.
PAYE_BRACKETS = [
    (0.0, 0.18, 0.0, 0.0),
    (237100.0, 0.26, 42678.0, 237100.0),
    (370500.0, 0.31, 77362.0, 370500.0),
    (512800.0, 0.36, 121475.0, 512800.0),
    (673000.0, 0.39, 179147.0, 673000.0),
    (857900.0, 0.41, 251258.0, 857900.0),
    (1817000.0, 0.45, 644489.0, 1817000.0),
]
PRIMARY_REBATE = 17235.0
UIF_RATE = 0.01
UIF_CEILING_MONTHLY = 177.12
SDL_RATE = 0.01


def calculate_paye(annual_taxable):
    """Annual PAYE for a taxable income using the bracket table and rebate."""
    if annual_taxable <= 0:
        return 0.0
    tax = 0.0
    for threshold, rate, base, above in reversed(PAYE_BRACKETS):
        if annual_taxable > threshold:
            tax = base + (annual_taxable - above) * rate
            break
    return max(0.0, tax - PRIMARY_REBATE)


class VumaPayrollPeriod(models.Model):
    _name = 'vuma.payroll.period'
    _description = 'Payroll Period'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state', 'payment_date')

    name = fields.Char(
        string='Period', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    payment_date = fields.Date(string='Payment Date')
    state = fields.Selection(
        [('draft', 'Draft'), ('calculated', 'Calculated'),
         ('reviewed', 'Reviewed'), ('posted', 'Posted'),
         ('paid', 'Paid'), ('closed', 'Closed')],
        string='Status', default='draft', required=True, tracking=True)
    payslip_ids = fields.One2many(
        'vuma.payslip', 'period_id', string='Payslips', copy=True)
    payslip_count = fields.Integer(compute='_compute_totals')
    total_gross = fields.Monetary(
        string='Gross', compute='_compute_totals', store=True,
        currency_field='currency_id')
    total_paye = fields.Monetary(
        string='PAYE', compute='_compute_totals', store=True,
        currency_field='currency_id')
    total_uif = fields.Monetary(
        string='UIF (Total)', compute='_compute_totals', store=True,
        currency_field='currency_id')
    total_sdl = fields.Monetary(
        string='SDL', compute='_compute_totals', store=True,
        currency_field='currency_id')
    total_net = fields.Monetary(
        string='Net Payable', compute='_compute_totals', store=True,
        currency_field='currency_id')
    total_employer_cost = fields.Monetary(
        string='Employer Cost', compute='_compute_totals', store=True,
        currency_field='currency_id')
    move_id = fields.Many2one(
        'account.move', string='Payroll Journal Entry', readonly=True, copy=False)
    payment_move_id = fields.Many2one(
        'account.move', string='Payment Entry', readonly=True, copy=False)
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.payroll.period') or _('New')
        return super().create(vals_list)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for period in self:
            if period.date_to < period.date_from:
                raise ValidationError(_('Payroll period end date cannot be before start date.'))

    @api.depends('payslip_ids.gross_wage', 'payslip_ids.paye',
                 'payslip_ids.uif_employee', 'payslip_ids.uif_employer',
                 'payslip_ids.sdl', 'payslip_ids.net_wage',
                 'payslip_ids.employer_cost')
    def _compute_totals(self):
        for period in self:
            slips = period.payslip_ids
            period.payslip_count = len(slips)
            period.total_gross = sum(slips.mapped('gross_wage'))
            period.total_paye = sum(slips.mapped('paye'))
            period.total_uif = sum(slips.mapped('uif_employee')) + sum(
                slips.mapped('uif_employer'))
            period.total_sdl = sum(slips.mapped('sdl'))
            period.total_net = sum(slips.mapped('net_wage'))
            period.total_employer_cost = sum(slips.mapped('employer_cost'))

    def action_calculate(self):
        for period in self:
            if period.state != 'draft':
                raise UserError(_('Only a draft payroll period can be calculated.'))
            # Generate approved commission lines for the period's rules first.
            rules = self.env['vuma.commission.rule'].search([
                ('company_id', '=', period.company_id.id),
                ('active', '=', True),
            ])
            for rule in rules:
                if (rule.date_from and rule.date_from > period.date_to) or (
                        rule.date_to and rule.date_to < period.date_from):
                    continue
                rule.action_generate()
            contracts = self.env['vuma.employment.contract'].search([
                ('company_id', '=', period.company_id.id),
                ('state', '=', 'active'),
                ('start_date', '<=', period.date_to),
                '|', ('end_date', '=', False), ('end_date', '>=', period.date_from),
            ])
            existing = {s.employee_id.id: s for s in period.payslip_ids}
            keep = []
            for contract in contracts:
                slip = existing.get(contract.employee_id.id)
                vals = {
                    'employee_id': contract.employee_id.id,
                    'contract_id': contract.id,
                    'period_id': period.id,
                    'company_id': period.company_id.id,
                    'basic_wage': contract.basic_wage,
                    'allowances': contract.total_allowances,
                }
                if slip:
                    if slip.state == 'draft':
                        slip.write(vals)
                    keep.append(slip.id)
                else:
                    slip = self.env['vuma.payslip'].create(vals)
                    keep.append(slip.id)
            # Remove stale draft slips for employees no longer on contract.
            stale = period.payslip_ids.filtered(
                lambda s: s.id not in keep and s.state == 'draft')
            stale.unlink()
            # Pull approved commission lines for each payslip's employee user.
            commission_lines = self.env['vuma.commission.line'].search([
                ('company_id', '=', period.company_id.id),
                ('state', '=', 'approved'),
                ('payslip_id', '=', False),
                ('invoice_date', '>=', period.date_from),
                ('invoice_date', '<=', period.date_to),
            ])
            for slip in period.payslip_ids:
                if slip.state != 'draft':
                    continue
                user = slip.employee_id.user_id
                lines = commission_lines.filtered(lambda l: l.user_id == user)
                slip.write({
                    'commission_amount': sum(lines.mapped('amount')),
                    'commission_line_ids': [Command.set(lines.ids)],
                })
            period.write({'state': 'calculated', 'payment_date': period.date_to + relativedelta(days=1)})
            self.env['vuma.audit.log'].log(period, 'post', note='Payroll calculated')
        return True

    def action_review(self):
        for period in self:
            if period.state != 'calculated':
                raise UserError(_('Only a calculated period can be reviewed.'))
            period.state = 'reviewed'
        return True

    def _vuma_require_account(self, field_name):
        account = self.company_id[field_name]
        if not account:
            raise UserError(_(
                'Configure %(field)s on company %(company)s before posting payroll.',
                field=field_name, company=self.company_id.name))
        return account

    def action_post(self):
        for period in self:
            if period.state != 'reviewed':
                raise UserError(_('Review the payroll period before posting.'))
            company = period.company_id
            expense = period._vuma_require_account('vuma_payroll_expense_account_id')
            payable = period._vuma_require_account('vuma_payroll_payable_account_id')
            paye_acc = period._vuma_require_account('vuma_paye_account_id')
            uif_acc = period._vuma_require_account('vuma_uif_account_id')
            sdl_acc = period._vuma_require_account('vuma_sdl_account_id')
            journal = company.vuma_salary_journal_id
            if not journal:
                raise UserError(_('Configure a Payroll Journal on the company.'))
            slips = period.payslip_ids
            gross = sum(slips.mapped('gross_wage'))
            paye = sum(slips.mapped('paye'))
            uif_emp = sum(slips.mapped('uif_employee'))
            uif_er = sum(slips.mapped('uif_employer'))
            sdl = sum(slips.mapped('sdl'))
            other = sum(slips.mapped('other_deductions'))
            net = sum(slips.mapped('net_wage'))
            employer_cost = gross + uif_er + sdl
            lines = [
                Command.create({
                    'name': _('Salaries and wages %s', period.name),
                    'account_id': expense.id,
                    'debit': employer_cost,
                    'credit': 0.0,
                }),
                Command.create({
                    'name': _('Net pay payable %s', period.name),
                    'account_id': payable.id,
                    'debit': 0.0,
                    'credit': net + other,
                }),
            ]
            if paye:
                lines.append(Command.create({
                    'name': _('PAYE %s', period.name),
                    'account_id': paye_acc.id, 'debit': 0.0, 'credit': paye}))
            if uif_emp + uif_er:
                lines.append(Command.create({
                    'name': _('UIF %s', period.name),
                    'account_id': uif_acc.id, 'debit': 0.0, 'credit': uif_emp + uif_er}))
            if sdl:
                lines.append(Command.create({
                    'name': _('SDL %s', period.name),
                    'account_id': sdl_acc.id, 'debit': 0.0, 'credit': sdl}))
            move = self.env['account.move'].with_company(company).create({
                'move_type': 'entry',
                'date': period.date_to,
                'ref': _('Payroll %s', period.name),
                'company_id': company.id,
                'journal_id': journal.id,
                'line_ids': lines,
            })
            move.action_post()
            slips.write({'state': 'posted', 'move_id': move.id})
            slips.mapped('commission_line_ids').write({'state': 'paid'})
            period.write({'state': 'posted', 'move_id': move.id})
            self.env['vuma.audit.log'].log(period, 'post', note='Payroll posted')
        return True

    def action_mark_paid(self):
        for period in self:
            if period.state != 'posted':
                raise UserError(_('Only a posted payroll period can be marked paid.'))
            company = period.company_id
            bank = company.vuma_payroll_bank_account_id
            payable = company.vuma_payroll_payable_account_id
            journal = company.vuma_salary_journal_id
            if bank and payable and journal:
                move = self.env['account.move'].with_company(company).create({
                    'move_type': 'entry',
                    'date': period.payment_date or fields.Date.context_today(period),
                    'ref': _('Payroll payment %s', period.name),
                    'company_id': company.id,
                    'journal_id': journal.id,
                    'line_ids': [
                        Command.create({
                            'name': _('Payroll payable %s', period.name),
                            'account_id': payable.id,
                            'debit': period.total_net,
                            'credit': 0.0,
                        }),
                        Command.create({
                            'name': _('Payroll bank payment %s', period.name),
                            'account_id': bank.id,
                            'debit': 0.0,
                            'credit': period.total_net,
                        }),
                    ],
                })
                move.action_post()
                period.payment_move_id = move.id
            period.write({
                'state': 'paid',
                'payment_date': period.payment_date or fields.Date.context_today(period),
            })
            period.payslip_ids.write({'state': 'paid'})
            self.env['vuma.audit.log'].log(period, 'post', note='Payroll paid')
        return True

    def action_close(self):
        for period in self:
            if period.state != 'paid':
                raise UserError(_('Pay the payroll period before closing it.'))
            period.state = 'closed'
        return True


class VumaPayslip(models.Model):
    _name = 'vuma.payslip'
    _description = 'Payslip'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_to desc, id desc'
    _vuma_audit_fields = ('state', 'net_wage')

    name = fields.Char(string='Payslip', compute='_compute_name', store=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True, index=True)
    contract_id = fields.Many2one(
        'vuma.employment.contract', string='Contract', required=True)
    period_id = fields.Many2one(
        'vuma.payroll.period', string='Payroll Period', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    date_from = fields.Date(related='period_id.date_from', store=True, readonly=True)
    date_to = fields.Date(related='period_id.date_to', store=True, readonly=True)
    basic_wage = fields.Monetary(string='Basic Wage', currency_field='currency_id')
    allowances = fields.Monetary(string='Allowances', currency_field='currency_id')
    overtime_amount = fields.Monetary(string='Overtime', currency_field='currency_id')
    commission_amount = fields.Monetary(
        string='Commission', currency_field='currency_id')
    bonus = fields.Monetary(string='Bonus', currency_field='currency_id')
    other_deductions = fields.Monetary(
        string='Other Deductions', currency_field='currency_id')
    gross_wage = fields.Monetary(
        string='Gross', compute='_compute_slip', store=True,
        currency_field='currency_id')
    paye = fields.Monetary(
        string='PAYE', compute='_compute_slip', store=True,
        currency_field='currency_id')
    uif_employee = fields.Monetary(
        string='UIF Employee', compute='_compute_slip', store=True,
        currency_field='currency_id')
    uif_employer = fields.Monetary(
        string='UIF Employer', compute='_compute_slip', store=True,
        currency_field='currency_id')
    sdl = fields.Monetary(
        string='SDL', compute='_compute_slip', store=True,
        currency_field='currency_id')
    net_wage = fields.Monetary(
        string='Net Pay', compute='_compute_slip', store=True,
        currency_field='currency_id')
    employer_cost = fields.Monetary(
        string='Employer Cost', compute='_compute_slip', store=True,
        currency_field='currency_id')
    state = fields.Selection(
        [('draft', 'Draft'), ('posted', 'Posted'), ('paid', 'Paid')],
        string='Status', default='draft', required=True, tracking=True)
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True)
    commission_line_ids = fields.One2many(
        'vuma.commission.line', 'payslip_id', string='Commission Lines')

    @api.depends('employee_id', 'date_from', 'date_to')
    def _compute_name(self):
        for slip in self:
            employee = slip.employee_id.name or ''
            period = ''
            if slip.date_from and slip.date_to:
                period = '%s to %s' % (slip.date_from, slip.date_to)
            slip.name = ('%s - %s' % (employee, period)).strip(' -') or _('Payslip')

    @api.depends('basic_wage', 'allowances', 'overtime_amount',
                 'commission_amount', 'bonus', 'other_deductions',
                 'contract_id.paye_exempt', 'contract_id.uif_exempt',
                 'contract_id.sdl_exempt', 'company_id.vuma_sdl_applicable')
    def _compute_slip(self):
        for slip in self:
            gross = (slip.basic_wage or 0.0) + (slip.allowances or 0.0) \
                + (slip.overtime_amount or 0.0) + (slip.commission_amount or 0.0) \
                + (slip.bonus or 0.0)
            contract = slip.contract_id
            if contract.paye_exempt:
                paye = 0.0
            else:
                annual = gross * 12.0
                paye = round(calculate_paye(annual) / 12.0, 2)
            if contract.uif_exempt:
                uif_emp = uif_er = 0.0
            else:
                uif = min(gross * UIF_RATE, UIF_CEILING_MONTHLY)
                uif_emp = round(uif, 2)
                uif_er = round(uif, 2)
            if contract.sdl_exempt or not slip.company_id.vuma_sdl_applicable:
                sdl = 0.0
            else:
                sdl = round(gross * SDL_RATE, 2)
            slip.gross_wage = round(gross, 2)
            slip.paye = paye
            slip.uif_employee = uif_emp
            slip.uif_employer = uif_er
            slip.sdl = sdl
            slip.net_wage = round(gross - paye - uif_emp - (slip.other_deductions or 0.0), 2)
            slip.employer_cost = round(gross + uif_er + sdl, 2)
