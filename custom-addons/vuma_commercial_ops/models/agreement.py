# -*- coding: utf-8 -*-
"""Customer agreements, rebates and claims."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaCustomerAgreement(models.Model):
    _name = 'vuma.customer.agreement'
    _description = 'Customer Rebate / Contract Agreement'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state', 'rebate_percent', 'target_amount')

    name = fields.Char(string='Agreement', required=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True,
        domain="[('customer_rank', '>', 0)]")
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    agreement_type = fields.Selection(
        [('volume_rebate', 'Volume Rebate'),
         ('growth_rebate', 'Growth Rebate'),
         ('contract_price', 'Contract Price'),
         ('marketing_support', 'Marketing Support')],
        string='Type', required=True, default='volume_rebate')
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    product_category_id = fields.Many2one(
        'product.category', string='Product Category (optional)')
    target_amount = fields.Monetary(
        string='Target Spend', currency_field='currency_id')
    rebate_percent = fields.Float(string='Rebate %', default=0.0)
    settlement_period = fields.Selection(
        [('monthly', 'Monthly'), ('quarterly', 'Quarterly'),
         ('annual', 'Annual')],
        string='Settlement', default='quarterly', required=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'),
         ('claimed', 'Claimed'), ('closed', 'Closed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    claim_ids = fields.One2many(
        'vuma.customer.rebate.claim', 'agreement_id', string='Claims')
    notes = fields.Text(string='Notes')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for agreement in self:
            if agreement.date_to < agreement.date_from:
                raise UserError(_('Agreement end date cannot be before start date.'))

    def action_activate(self):
        self.write({'state': 'active'})
        return True

    def action_close(self):
        self.write({'state': 'closed'})
        return True

    def action_compute_claim(self):
        for agreement in self:
            if agreement.state not in ('active', 'claimed'):
                raise UserError(_('Activate the agreement before calculating a claim.'))
            domain = [
                ('company_id', '=', agreement.company_id.id),
                ('partner_id', '=', agreement.partner_id.id),
                ('move_type', 'in', ('out_invoice', 'out_refund')),
                ('state', '=', 'posted'),
                ('invoice_date', '>=', agreement.date_from),
                ('invoice_date', '<=', agreement.date_to),
            ]
            moves = self.env['account.move'].search(domain)
            base = 0.0
            for move in moves:
                line_domain = [
                    ('move_id', '=', move.id), ('display_type', '=', 'product')]
                if agreement.product_category_id:
                    line_domain.append((
                        'product_id.categ_id', '=', agreement.product_category_id.id))
                lines = self.env['account.move.line'].search(line_domain)
                subtotal = sum(lines.mapped('price_subtotal'))
                base += -subtotal if move.move_type == 'out_refund' else subtotal
            base = round(base, 2)
            if agreement.target_amount and base < agreement.target_amount:
                continue
            if base <= 0:
                continue
            amount = round(base * (agreement.rebate_percent or 0.0) / 100.0, 2)
            existing = agreement.claim_ids.filtered(
                lambda c: c.state == 'draft')
            if existing:
                existing.write({'sales_base': base, 'rebate_amount': amount})
            else:
                self.env['vuma.customer.rebate.claim'].create({
                    'agreement_id': agreement.id,
                    'partner_id': agreement.partner_id.id,
                    'company_id': agreement.company_id.id,
                    'sales_base': base,
                    'rebate_percent': agreement.rebate_percent,
                    'rebate_amount': amount,
                })
            agreement.state = 'claimed'
        return True


class VumaCustomerRebateClaim(models.Model):
    _name = 'vuma.customer.rebate.claim'
    _description = 'Customer Rebate Claim'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'rebate_amount')

    name = fields.Char(
        string='Claim', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    agreement_id = fields.Many2one(
        'vuma.customer.agreement', string='Agreement', required=True,
        ondelete='cascade', index=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    date = fields.Date(
        string='Claim Date', default=fields.Date.context_today, required=True)
    sales_base = fields.Monetary(
        string='Qualifying Sales', currency_field='currency_id')
    rebate_percent = fields.Float(string='Rebate %')
    rebate_amount = fields.Monetary(
        string='Rebate Amount', currency_field='currency_id')
    state = fields.Selection(
        [('draft', 'Draft'), ('approved', 'Approved'),
         ('credited', 'Credited'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    credit_note_id = fields.Many2one(
        'account.move', string='Credit Note', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.customer.rebate.claim') or _('New')
        return super().create(vals_list)

    def action_approve(self):
        self.write({'state': 'approved'})
        return True

    def action_create_credit_note(self):
        for claim in self:
            if claim.credit_note_id:
                continue
            account = self.env['account.account'].search([
                ('company_ids', 'in', claim.company_id.id),
                ('account_type', '=', 'income')], limit=1)
            if not account:
                raise UserError(_('No income account found for the credit note.'))
            move = self.env['account.move'].with_company(claim.company_id).create({
                'move_type': 'out_refund',
                'partner_id': claim.partner_id.id,
                'company_id': claim.company_id.id,
                'invoice_origin': claim.name,
                'invoice_date': fields.Date.context_today(claim),
                'invoice_line_ids': [Command.create({
                    'name': _('Customer rebate %s', claim.agreement_id.name),
                    'account_id': account.id,
                    'quantity': 1.0,
                    'price_unit': claim.rebate_amount,
                    'tax_ids': [(6, 0, [])],
                })],
            })
            move.action_post()
            claim.write({'credit_note_id': move.id, 'state': 'credited'})
            self.env['vuma.audit.log'].log(
                claim, 'post', note='Rebate credit note %s' % move.name)
        return True
