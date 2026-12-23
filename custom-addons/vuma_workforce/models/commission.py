# -*- coding: utf-8 -*-
"""Sales commission rules and lines feeding payslips."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaCommissionRule(models.Model):
    _name = 'vuma.commission.rule'
    _description = 'Sales Commission Rule'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'id desc'
    _vuma_audit_fields = ('active', 'rate_percent')

    name = fields.Char(string='Rule', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    user_id = fields.Many2one(
        'res.users', string='Salesperson', required=True, index=True)
    product_category_id = fields.Many2one(
        'product.category', string='Product Category (optional)')
    rate_percent = fields.Float(
        string='Commission %', required=True, default=5.0)
    date_from = fields.Date(string='From')
    date_to = fields.Date(string='To')
    active = fields.Boolean(default=True)
    line_ids = fields.One2many(
        'vuma.commission.line', 'rule_id', string='Commission Lines')
    notes = fields.Text(string='Notes')

    def action_generate(self):
        """Recalculate draft commission lines from posted customer invoices."""
        MoveLine = self.env['account.move.line']
        Line = self.env['vuma.commission.line']
        for rule in self:
            existing = rule.line_ids.filtered(lambda l: l.state == 'draft')
            if existing:
                existing.unlink()
            domain = [
                ('company_id', '=', rule.company_id.id),
                ('move_type', 'in', ('out_invoice', 'out_refund')),
                ('state', '=', 'posted'),
                ('invoice_user_id', '=', rule.user_id.id),
                ('invoice_date', '!=', False),
            ]
            if rule.date_from:
                domain.append(('invoice_date', '>=', rule.date_from))
            if rule.date_to:
                domain.append(('invoice_date', '<=', rule.date_to))
            moves = self.env['account.move'].search(domain)
            for move in moves:
                line_domain = [
                    ('move_id', '=', move.id),
                    ('display_type', '=', 'product'),
                ]
                if rule.product_category_id:
                    line_domain.append((
                        'product_id.categ_id', '=', rule.product_category_id.id))
                inv_lines = MoveLine.search(line_domain)
                base = sum(inv_lines.mapped('price_subtotal'))
                if move.move_type == 'out_refund':
                    base = -base
                if round(base, 2) <= 0:
                    continue
                Line.create({
                    'rule_id': rule.id,
                    'company_id': rule.company_id.id,
                    'user_id': rule.user_id.id,
                    'invoice_id': move.id,
                    'invoice_date': move.invoice_date,
                    'partner_id': move.partner_id.id,
                    'base_amount': round(base, 2),
                    'rate_percent': rule.rate_percent,
                    'amount': round(base * rule.rate_percent / 100.0, 2),
                })
        return True

    def action_approve(self):
        for rule in self:
            rule.line_ids.filtered(lambda l: l.state == 'draft').write({'state': 'approved'})
        return True


class VumaCommissionLine(models.Model):
    _name = 'vuma.commission.line'
    _description = 'Sales Commission Line'
    _inherit = ['mail.thread']
    _order = 'invoice_date desc, id desc'

    rule_id = fields.Many2one(
        'vuma.commission.rule', string='Rule', ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    user_id = fields.Many2one(
        'res.users', string='Salesperson', required=True, index=True)
    invoice_id = fields.Many2one(
        'account.move', string='Invoice', required=True, index=True)
    invoice_date = fields.Date(string='Invoice Date', required=True)
    partner_id = fields.Many2one('res.partner', string='Customer')
    base_amount = fields.Monetary(
        string='Sales Base', currency_field='currency_id')
    rate_percent = fields.Float(string='Rate %')
    amount = fields.Monetary(
        string='Commission', currency_field='currency_id')
    state = fields.Selection(
        [('draft', 'Draft'), ('approved', 'Approved'), ('paid', 'Paid')],
        string='Status', default='draft', required=True, tracking=True)
    payslip_id = fields.Many2one(
        'vuma.payslip', string='Payslip', readonly=True, copy=False)

    def action_approve(self):
        for line in self:
            if line.state != 'draft':
                raise UserError(_('Only draft commission lines can be approved.'))
            line.state = 'approved'
        return True
