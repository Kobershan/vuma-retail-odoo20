# -*- coding: utf-8 -*-
"""Bank coding rules applied to statement lines during CSV import."""
from odoo import _, api, fields, models


class VumaBankRule(models.Model):
    _name = 'vuma.bank.rule'
    _description = 'Bank Coding Rule'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(string='Rule', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    journal_id = fields.Many2one(
        'account.journal', string='Journal',
        domain="[('company_id', '=', company_id), ('type', 'in', ('bank','cash'))]")
    direction = fields.Selection(
        [('any', 'Any'), ('in', 'Money In'), ('out', 'Money Out')],
        string='Direction', default='any', required=True)
    match_text = fields.Char(
        string='Label Contains',
        help='Case-insensitive text matched against the statement reference/description.')
    partner_id = fields.Many2one(
        'res.partner', string='Set Partner',
        help='Partner written on the statement line when the rule matches.')
    counterpart_account_id = fields.Many2one(
        'account.account', string='Counterpart Account', required=True,
        domain="[('account_type', '!=', 'off_balance')]")
    amount_min = fields.Float(string='Min Amount (absolute)')
    amount_max = fields.Float(string='Max Amount (absolute)')
    active = fields.Boolean(default=True)

    def _vuma_matches(self, rule, journal, amount, text, partner):
        if rule.journal_id and rule.journal_id != journal:
            return False
        if rule.direction == 'in' and amount <= 0:
            return False
        if rule.direction == 'out' and amount >= 0:
            return False
        absolute = abs(amount)
        if rule.amount_min and absolute < rule.amount_min:
            return False
        if rule.amount_max and absolute > rule.amount_max:
            return False
        if rule.match_text:
            haystack = ((text or '') + ' ' + (partner.name if partner else '')).lower()
            if rule.match_text.lower() not in haystack:
                return False
        return True

    @api.model
    def _vuma_match(self, journal, amount, text, partner=None):
        rules = self.search([
            ('company_id', '=', journal.company_id.id),
            ('active', '=', True),
        ], order='sequence, id')
        for rule in rules:
            if rule._vuma_matches(rule, journal, amount, text, partner):
                return rule
        return False


class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    vuma_bank_rule_id = fields.Many2one(
        'vuma.bank.rule', string='Bank Rule', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        matched_rule_ids = []
        if self.env.context.get('vuma_bank_rule_apply'):
            Rule = self.env['vuma.bank.rule']
            for vals in vals_list:
                matched_rule_ids.append(None)
                if vals.get('counterpart_account_id') or not vals.get('journal_id'):
                    continue
                journal = self.env['account.journal'].browse(vals['journal_id'])
                partner = self.env['res.partner'].browse(
                    vals['partner_id']) if vals.get('partner_id') else None
                text = ' '.join(filter(None, [
                    vals.get('payment_ref'), vals.get('ref')]))
                rule = Rule._vuma_match(
                    journal, vals.get('amount') or 0.0, text, partner)
                if rule:
                    vals['counterpart_account_id'] = rule.counterpart_account_id.id
                    if rule.partner_id and not vals.get('partner_id'):
                        vals['partner_id'] = rule.partner_id.id
                    matched_rule_ids[-1] = rule.id
        lines = super().create(vals_list)
        for line, rule_id in zip(lines, matched_rule_ids):
            if rule_id:
                line.vuma_bank_rule_id = rule_id
        return lines


class VumaBankImport(models.TransientModel):
    _inherit = 'vuma.bank.import'

    apply_rules = fields.Boolean(string='Apply Bank Rules', default=True)

    def action_import(self):
        return super(VumaBankImport, self.with_context(
            vuma_bank_rule_apply=self.apply_rules)).action_import()
