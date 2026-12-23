# -*- coding: utf-8 -*-
"""Intercompany recharges invoiced and billed in both companies."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_intercompany_partner_id = fields.Many2one(
        'res.partner', string='Intercompany Partner',
        help='Shared partner (no company restriction) used on intercompany invoices/bills.')

    def _vuma_get_intercompany_partner(self):
        self.ensure_one()
        partner = self.vuma_intercompany_partner_id
        if partner and not partner.company_id:
            return partner
        company_partner = self.partner_id
        if company_partner and not company_partner.company_id:
            self.vuma_intercompany_partner_id = company_partner.id
            return company_partner
        partner = self.env['res.partner'].sudo().create({
            'name': '%s (Intercompany)' % self.name,
            'company_id': False,
            'is_company': True,
            'vat': self.vat,
            'street': self.street,
        })
        self.vuma_intercompany_partner_id = partner.id
        return partner


class VumaIntercompanyRecharge(models.Model):
    _name = 'vuma.intercompany.recharge'
    _description = 'Intercompany Recharge'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    from_company_id = fields.Many2one(
        'res.company', string='Billing Company', required=True,
        default=lambda self: self.env.company)
    to_company_id = fields.Many2one(
        'res.company', string='Charged Company', required=True)
    date = fields.Date(
        string='Date', default=fields.Date.context_today, required=True)
    description = fields.Char(string='Description', required=True)
    amount = fields.Float(string='Amount', required=True)
    income_account_id = fields.Many2one(
        'account.account', string='Income Account (Billing Company)', required=True,
        domain="[('account_type', '=', 'income')]")
    expense_account_id = fields.Many2one(
        'account.account', string='Expense Account (Charged Company)', required=True,
        domain="[('account_type', 'like', 'expense')]")
    state = fields.Selection(
        [('draft', 'Draft'), ('posted', 'Posted'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    invoice_id = fields.Many2one('account.move', string='Intercompany Invoice', readonly=True)
    bill_id = fields.Many2one('account.move', string='Intercompany Bill', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.intercompany.recharge') or _('New')
        return super().create(vals_list)

    def action_post(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only a draft recharge can be posted.'))
            if rec.from_company_id == rec.to_company_id:
                raise UserError(_('Billing and charged companies must be different.'))
            from_partner = rec.from_company_id._vuma_get_intercompany_partner()
            to_partner = rec.to_company_id._vuma_get_intercompany_partner()
            if not from_partner or not to_partner:
                raise UserError(_('Both companies need a linked partner.'))
            invoice = self.env['account.move'].with_company(rec.from_company_id).create({
                'move_type': 'out_invoice',
                'company_id': rec.from_company_id.id,
                'partner_id': to_partner.id,
                'invoice_date': rec.date,
                'invoice_origin': rec.name,
                'invoice_line_ids': [Command.create({
                    'name': rec.description,
                    'account_id': rec.income_account_id.id,
                    'quantity': 1.0,
                    'price_unit': rec.amount,
                    'tax_ids': [(6, 0, [])],
                })],
            })
            invoice.action_post()
            bill = self.env['account.move'].with_company(rec.to_company_id).create({
                'move_type': 'in_invoice',
                'company_id': rec.to_company_id.id,
                'partner_id': from_partner.id,
                'invoice_date': rec.date,
                'ref': rec.name,
                'invoice_line_ids': [Command.create({
                    'name': rec.description,
                    'account_id': rec.expense_account_id.id,
                    'quantity': 1.0,
                    'price_unit': rec.amount,
                    'tax_ids': [(6, 0, [])],
                })],
            })
            bill.action_post()
            rec.write({
                'state': 'posted',
                'invoice_id': invoice.id,
                'bill_id': bill.id,
            })
            self.env['vuma.audit.log'].log(rec, 'post', note='Intercompany recharge posted')
        return True
