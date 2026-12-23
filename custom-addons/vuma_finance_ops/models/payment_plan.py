# -*- coding: utf-8 -*-
"""Customer payment plans."""
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaPaymentPlan(models.Model):
    _name = 'vuma.payment.plan'
    _description = 'Customer Payment Plan'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'start_date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Plan', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True)
    invoice_ids = fields.Many2many(
        'account.move', string='Invoices',
        domain="[('partner_id', '=', partner_id), ('move_type', '=', 'out_invoice'), ('state', '=', 'posted')]")
    total_amount = fields.Monetary(
        string='Total', currency_field='currency_id', compute='_compute_total', store=True)
    instalment_count = fields.Integer(string='Instalments', default=3, required=True)
    start_date = fields.Date(
        string='First Due Date', required=True,
        default=fields.Date.context_today)
    period_days = fields.Integer(string='Interval (days)', default=30)
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'), ('done', 'Done'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.payment.plan.line', 'plan_id', string='Schedule', copy=True)
    paid_amount = fields.Monetary(
        string='Paid', compute='_compute_paid', store=True,
        currency_field='currency_id')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.payment.plan') or _('New')
        return super().create(vals_list)

    @api.depends('invoice_ids.amount_residual')
    def _compute_total(self):
        for plan in self:
            plan.total_amount = sum(plan.invoice_ids.mapped('amount_residual'))

    @api.depends('line_ids.paid', 'line_ids.amount')
    def _compute_paid(self):
        for plan in self:
            plan.paid_amount = sum(plan.line_ids.filtered('paid').mapped('amount'))

    def action_generate_schedule(self):
        for plan in self:
            if plan.instalment_count <= 0:
                raise UserError(_('Instalment count must be positive.'))
            plan.line_ids.unlink()
            total = plan.total_amount or sum(plan.invoice_ids.mapped('amount_residual'))
            if total <= 0:
                raise UserError(_('The plan has no outstanding invoice balance.'))
            base = round(total / plan.instalment_count, 2)
            assigned = 0.0
            for index in range(plan.instalment_count):
                if index == plan.instalment_count - 1:
                    amount = round(total - assigned, 2)
                else:
                    amount = base
                    assigned += amount
                self.env['vuma.payment.plan.line'].create({
                    'plan_id': plan.id,
                    'due_date': plan.start_date + timedelta(
                        days=plan.period_days * index),
                    'amount': amount,
                })
            plan.state = 'active'
        return True

    def action_mark_done(self):
        self.write({'state': 'done'})
        return True


class VumaPaymentPlanLine(models.Model):
    _name = 'vuma.payment.plan.line'
    _description = 'Payment Plan Instalment'
    _order = 'due_date, id'

    plan_id = fields.Many2one(
        'vuma.payment.plan', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(
        related='plan_id.currency_id', readonly=True)
    due_date = fields.Date(string='Due Date', required=True)
    amount = fields.Monetary(string='Amount', currency_field='currency_id')
    paid = fields.Boolean(string='Paid')
    paid_date = fields.Date(string='Paid On')
    payment_id = fields.Many2one('account.payment', string='Payment')

    def action_mark_paid(self):
        self.write({'paid': True, 'paid_date': fields.Date.context_today(self)})
        return True
