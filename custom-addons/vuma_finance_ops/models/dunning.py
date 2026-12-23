# -*- coding: utf-8 -*-
"""Automated dunning cadence."""
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


class VumaDunningRule(models.Model):
    _name = 'vuma.dunning.rule'
    _description = 'Dunning Automation Rule'
    _order = 'sequence, id'

    name = fields.Char(string='Rule', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    sequence = fields.Integer(default=10)
    days_overdue_min = fields.Integer(string='Days Overdue From', default=1)
    days_overdue_max = fields.Integer(string='Days Overdue To', default=7)
    letter_type = fields.Selection(
        [('reminder', 'Payment Reminder'), ('final', 'Final Demand'),
         ('hold', 'Credit Hold Notice'), ('legal', 'Legal Handover'),
         ('ack', 'Payment Acknowledgement')],
        string='Letter Type', required=True, default='reminder')
    cooldown_days = fields.Integer(string='Cooldown Days', default=7)
    auto_send = fields.Boolean(string='Auto Send Email', default=False)
    active = fields.Boolean(default=True)

    def action_generate_letters(self):
        today = fields.Date.context_today(self)
        Letter = self.env['vuma.dunning.letter']
        created = Letter.browse()
        for rule in self:
            invoices = self.env['account.move'].search([
                ('company_id', '=', rule.company_id.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('amount_residual', '>', 0),
                ('invoice_date_due', '<', today),
            ])
            per_partner = {}
            for invoice in invoices:
                partner = invoice.partner_id.commercial_partner_id or invoice.partner_id
                days = (today - invoice.invoice_date_due).days
                if days < rule.days_overdue_min or days > rule.days_overdue_max:
                    continue
                bucket = per_partner.setdefault(partner.id, {
                    'partner': partner, 'amount': 0.0, 'oldest_days': 0})
                bucket['amount'] += invoice.amount_residual
                bucket['oldest_days'] = max(bucket['oldest_days'], days)
            for data in per_partner.values():
                partner = data['partner']
                recent = Letter.search([
                    ('company_id', '=', rule.company_id.id),
                    ('partner_id', '=', partner.id),
                    ('letter_type', '=', rule.letter_type),
                    ('date', '>=', today - relativedelta(days=rule.cooldown_days)),
                ], limit=1)
                if recent:
                    continue
                letter = Letter.create({
                    'partner_id': partner.id,
                    'company_id': rule.company_id.id,
                    'date': today,
                    'letter_type': rule.letter_type,
                    'amount_overdue': data['amount'],
                })
                letter.action_generate_body()
                if rule.auto_send:
                    letter.action_mark_sent()
                    if partner.email:
                        self.env['mail.mail'].sudo().create({
                            'subject': _('%s - overdue account', rule.company_id.name),
                            'body_html': letter.body,
                            'email_to': partner.email,
                            'model': 'vuma.dunning.letter',
                            'res_id': letter.id,
                        })
                created |= letter
        return created

    @api.model
    def _cron_dunning_automation(self):
        rules = self.search([('active', '=', True), ('company_id', '=', self.env.company.id)])
        if not rules:
            rules = self.search([('active', '=', True)])
        count = 0
        for rule in rules:
            count += len(rule.action_generate_letters())
        return count
