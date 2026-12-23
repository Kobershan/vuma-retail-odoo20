# -*- coding: utf-8 -*-
"""Group consolidation with intercompany eliminations."""
from odoo import _, api, fields, models


class VumaConsolidationWizard(models.TransientModel):
    _name = 'vuma.consolidation.wizard'
    _description = 'Group Consolidation'

    company_ids = fields.Many2many(
        'res.company', string='Companies', required=True)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    include_eliminations = fields.Boolean(string='Eliminate Intercompany', default=True)
    line_ids = fields.One2many(
        'vuma.consolidation.line', 'wizard_id', string='Consolidated Lines')
    revenue_gross = fields.Float(string='Revenue (Gross)', readonly=True)
    revenue_net = fields.Float(string='Revenue (Consolidated)', readonly=True)
    expense_gross = fields.Float(string='Expenses (Gross)', readonly=True)
    expense_net = fields.Float(string='Expenses (Consolidated)', readonly=True)
    net_profit = fields.Float(string='Net Profit', readonly=True)
    total_assets = fields.Float(string='Total Assets', readonly=True)
    total_liabilities = fields.Float(string='Total Liabilities', readonly=True)
    total_equity = fields.Float(string='Total Equity', readonly=True)

    def _category(self, account_type):
        if account_type in ('income', 'income_other'):
            return 'revenue'
        if account_type and ('expense' in account_type):
            return 'expense'
        if account_type and account_type.startswith('asset'):
            return 'asset'
        if account_type and account_type.startswith('liability'):
            return 'liability'
        if account_type == 'equity':
            return 'equity'
        return 'other'

    def action_compute(self):
        self.ensure_one()
        if not self.company_ids:
            raise ValueError(_('Select at least one company.'))
        self.line_ids.unlink()
        company_partner_ids = set(self.company_ids.mapped('partner_id').ids)
        move_lines = self.env['account.move.line'].search([
            ('company_id', 'in', self.company_ids.ids),
            ('parent_state', '=', 'posted'),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ])
        per_account = {}
        per_account_elim = {}
        for line in move_lines:
            account = line.account_id
            bucket = per_account.setdefault(account.id, {
                'account': account, 'balance': 0.0})
            bucket['balance'] += line.balance
            # Intercompany transactions: documents whose partner is another
            # selected company inside the group.
            if (self.include_eliminations and line.partner_id
                    and line.partner_id.id in company_partner_ids
                    and line.move_id.move_type in (
                        'out_invoice', 'out_refund', 'in_invoice', 'in_refund')):
                elim = per_account_elim.setdefault(account.id, 0.0)
                per_account_elim[account.id] = elim + line.balance
        Line = self.env['vuma.consolidation.line']
        for account_id, data in per_account.items():
            account = data['account']
            elimination = per_account_elim.get(account_id, 0.0)
            Line.create({
                'wizard_id': self.id,
                'account_id': account.id,
                'account_code': account.code,
                'account_name': account.name,
                'account_type': account.account_type,
                'category': self._category(account.account_type),
                'gross_balance': round(data['balance'], 2),
                'elimination': round(elimination, 2),
                'net_balance': round(data['balance'] - elimination, 2),
            })
        lines = self.line_ids
        revenue = lines.filtered(lambda l: l.category == 'revenue')
        expense = lines.filtered(lambda l: l.category == 'expense')
        assets = lines.filtered(lambda l: l.category == 'asset')
        liabilities = lines.filtered(lambda l: l.category == 'liability')
        equity = lines.filtered(lambda l: l.category == 'equity')
        self.write({
            'revenue_gross': round(sum(-l.gross_balance for l in revenue), 2),
            'revenue_net': round(sum(-l.net_balance for l in revenue), 2),
            'expense_gross': round(sum(l.gross_balance for l in expense), 2),
            'expense_net': round(sum(l.net_balance for l in expense), 2),
            'net_profit': round(
                sum(-l.net_balance for l in revenue)
                - sum(l.net_balance for l in expense), 2),
            'total_assets': round(sum(l.net_balance for l in assets), 2),
            'total_liabilities': round(sum(-l.net_balance for l in liabilities), 2),
            'total_equity': round(sum(-l.net_balance for l in equity), 2),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaConsolidationLine(models.TransientModel):
    _name = 'vuma.consolidation.line'
    _description = 'Consolidated Account Line'
    _order = 'account_code, id'

    wizard_id = fields.Many2one(
        'vuma.consolidation.wizard', required=True, ondelete='cascade', index=True)
    account_id = fields.Many2one('account.account', string='Account')
    account_code = fields.Char(string='Code')
    account_name = fields.Char(string='Account')
    account_type = fields.Char(string='Type')
    category = fields.Selection(
        [('revenue', 'Revenue'), ('expense', 'Expense'), ('asset', 'Asset'),
         ('liability', 'Liability'), ('equity', 'Equity'), ('other', 'Other')],
        string='Category')
    gross_balance = fields.Float(string='Gross Balance')
    elimination = fields.Float(string='Intercompany Elimination')
    net_balance = fields.Float(string='Consolidated Balance')
