# -*- coding: utf-8 -*-
"""Accruals, prepayments and deferred income."""
from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaAccrual(models.Model):
    _name = 'vuma.accrual'
    _description = 'Accrual / Prepayment / Deferred Income'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'start_date desc, id desc'
    _vuma_audit_fields = ('state', 'amount')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    accrual_type = fields.Selection(
        [('accrual_expense', 'Accrued Expense'),
         ('prepayment', 'Prepayment'),
         ('deferred_income', 'Deferred Income')],
        string='Type', required=True, default='accrual_expense')
    partner_id = fields.Many2one('res.partner', string='Partner')
    description = fields.Text(string='Description')
    amount = fields.Monetary(
        string='Total Amount', currency_field='currency_id', required=True)
    start_date = fields.Date(string='Start Date', required=True)
    end_date = fields.Date(string='End Date', required=True)
    expense_account_id = fields.Many2one(
        'account.account', string='P&L Account', required=True,
        help='Expense account for accruals/prepayments, income account for deferred income.')
    balance_account_id = fields.Many2one(
        'account.account', string='Balance Sheet Account', required=True,
        help='Accrued liability, prepaid asset or deferred income liability.')
    offset_account_id = fields.Many2one(
        'account.account', string='Offset Account',
        help='Bank/AR account posted at start of a prepayment or deferred income.')
    journal_id = fields.Many2one(
        'account.journal', string='Journal', required=True,
        domain="[('company_id', '=', company_id), ('type', '=', 'general')]")
    state = fields.Selection(
        [('draft', 'Draft'), ('running', 'Running'), ('closed', 'Closed'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.accrual.line', 'accrual_id', string='Schedule', copy=True)
    initial_move_id = fields.Many2one('account.move', string='Initial Entry', readonly=True)
    posted_amount = fields.Monetary(
        string='Posted', compute='_compute_totals', store=True,
        currency_field='currency_id')
    remaining_amount = fields.Monetary(
        string='Unposted', compute='_compute_totals', store=True,
        currency_field='currency_id')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.accrual') or _('New')
        return super().create(vals_list)

    @api.depends('amount', 'line_ids.amount', 'line_ids.state')
    def _compute_totals(self):
        for accrual in self:
            accrual.posted_amount = sum(accrual.line_ids.filtered(
                lambda l: l.state == 'posted').mapped('amount'))
            accrual.remaining_amount = (accrual.amount or 0.0) - accrual.posted_amount

    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for accrual in self:
            if accrual.end_date < accrual.start_date:
                raise UserError(_('End date cannot be before start date.'))

    def _build_schedule(self):
        for accrual in self:
            accrual.line_ids.unlink()
            months = []
            current = accrual.start_date.replace(day=1)
            last = accrual.end_date.replace(day=1)
            while current <= last:
                months.append(current)
                current += relativedelta(months=1)
            if not months:
                months = [accrual.start_date]
            base = round((accrual.amount or 0.0) / len(months), 2)
            assigned = 0.0
            lines = []
            for index, month in enumerate(months):
                if index == len(months) - 1:
                    value = round((accrual.amount or 0.0) - assigned, 2)
                else:
                    value = base
                    assigned += value
                due = month
                if index == 0:
                    due = accrual.start_date
                elif index == len(months) - 1:
                    due = accrual.end_date
                lines.append(Command.create({
                    'date': due, 'amount': value, 'state': 'draft',
                }))
            accrual.line_ids = lines

    def _post_move(self, reference, lines, date):
        return self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'entry',
            'date': date,
            'ref': reference,
            'company_id': self.company_id.id,
            'journal_id': self.journal_id.id,
            'line_ids': lines,
        })

    def action_confirm(self):
        for accrual in self:
            if accrual.state != 'draft':
                raise UserError(_('Only a draft accrual can be confirmed.'))
            if not accrual.line_ids:
                accrual._build_schedule()
            if accrual.accrual_type in ('prepayment', 'deferred_income'):
                if not accrual.offset_account_id:
                    raise UserError(_('Select an offset account for prepayments and deferred income.'))
                if accrual.accrual_type == 'prepayment':
                    lines = [
                        Command.create({
                            'name': _('Prepayment %s', accrual.name),
                            'account_id': accrual.balance_account_id.id,
                            'debit': accrual.amount, 'credit': 0.0,
                        }),
                        Command.create({
                            'name': _('Prepayment %s', accrual.name),
                            'account_id': accrual.offset_account_id.id,
                            'debit': 0.0, 'credit': accrual.amount,
                        }),
                    ]
                else:
                    lines = [
                        Command.create({
                            'name': _('Deferred income %s', accrual.name),
                            'account_id': accrual.offset_account_id.id,
                            'debit': accrual.amount, 'credit': 0.0,
                        }),
                        Command.create({
                            'name': _('Deferred income %s', accrual.name),
                            'account_id': accrual.balance_account_id.id,
                            'debit': 0.0, 'credit': accrual.amount,
                        }),
                    ]
                move = accrual._post_move(_('Initial %s', accrual.name), lines, accrual.start_date)
                move.action_post()
                accrual.initial_move_id = move.id
            accrual.state = 'running'
            self.env['vuma.audit.log'].log(accrual, 'approve', note='Accrual confirmed')
        return True

    def _post_line(self, line):
        accrual = line.accrual_id
        if accrual.accrual_type == 'accrual_expense':
            lines = [
                Command.create({
                    'name': _('Accrual %s', accrual.name),
                    'account_id': accrual.expense_account_id.id,
                    'debit': line.amount, 'credit': 0.0,
                }),
                Command.create({
                    'name': _('Accrual %s', accrual.name),
                    'account_id': accrual.balance_account_id.id,
                    'debit': 0.0, 'credit': line.amount,
                }),
            ]
        elif accrual.accrual_type == 'prepayment':
            lines = [
                Command.create({
                    'name': _('Amortise prepayment %s', accrual.name),
                    'account_id': accrual.expense_account_id.id,
                    'debit': line.amount, 'credit': 0.0,
                }),
                Command.create({
                    'name': _('Amortise prepayment %s', accrual.name),
                    'account_id': accrual.balance_account_id.id,
                    'debit': 0.0, 'credit': line.amount,
                }),
            ]
        else:
            lines = [
                Command.create({
                    'name': _('Release deferred income %s', accrual.name),
                    'account_id': accrual.balance_account_id.id,
                    'debit': line.amount, 'credit': 0.0,
                }),
                Command.create({
                    'name': _('Release deferred income %s', accrual.name),
                    'account_id': accrual.expense_account_id.id,
                    'debit': 0.0, 'credit': line.amount,
                }),
            ]
        move = accrual._post_move(_('Schedule %s', accrual.name), lines, line.date)
        move.action_post()
        line.write({'state': 'posted', 'move_id': move.id})

    def action_post_due(self):
        today = fields.Date.context_today(self)
        for accrual in self:
            if accrual.state != 'running':
                continue
            due_lines = accrual.line_ids.filtered(
                lambda l: l.state == 'draft' and l.date <= today)
            for line in due_lines:
                accrual._post_line(line)
            if accrual.line_ids and all(l.state == 'posted' for l in accrual.line_ids):
                accrual.state = 'closed'
        return True

    def action_post_all(self):
        for accrual in self.filtered(lambda a: a.state == 'running'):
            for line in accrual.line_ids.filtered(lambda l: l.state == 'draft'):
                accrual._post_line(line)
            accrual.state = 'closed'
        return True

    @api.model
    def _cron_post_due(self):
        return self.search([('state', '=', 'running')]).action_post_due()


class VumaAccrualLine(models.Model):
    _name = 'vuma.accrual.line'
    _description = 'Accrual Schedule Line'
    _order = 'date, id'

    accrual_id = fields.Many2one(
        'vuma.accrual', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='accrual_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(
        related='accrual_id.currency_id', readonly=True)
    date = fields.Date(string='Posting Date', required=True)
    amount = fields.Monetary(string='Amount', currency_field='currency_id')
    state = fields.Selection(
        [('draft', 'Draft'), ('posted', 'Posted')],
        string='Status', default='draft', required=True)
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True)
