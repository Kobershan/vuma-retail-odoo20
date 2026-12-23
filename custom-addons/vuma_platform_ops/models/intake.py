# -*- coding: utf-8 -*-
"""Accounts payable document intake."""
import base64
import re
from datetime import date

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes


class VumaDocumentIntake(models.Model):
    _name = 'vuma.document.intake'
    _description = 'AP Document Intake'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    partner_id = fields.Many2one('res.partner', string='Supplier')
    email_from = fields.Char(string='Sender Email')
    subject = fields.Char(string='Subject')
    document = fields.Binary(string='Invoice Document', attachment=True, required=True)
    document_name = fields.Char(string='File Name')
    invoice_date = fields.Date(string='Detected Invoice Date')
    detected_amount = fields.Monetary(
        string='Detected Amount', currency_field='currency_id')
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    notes = fields.Text(string='Notes')
    state = fields.Selection(
        [('new', 'New'), ('processed', 'Bill Created'), ('discarded', 'Discarded')],
        string='Status', default='new', required=True, tracking=True)
    invoice_id = fields.Many2one('account.move', string='Draft Bill', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.document.intake') or _('New')
        return super().create(vals_list)

    def action_parse_metadata(self):
        for intake in self:
            text = intake.document_name or ''
            match = re.search(r'(\d{4})[-_]?(\d{2})[-_]?(\d{2})', text)
            if match:
                try:
                    intake.invoice_date = date(
                        int(match.group(1)), int(match.group(2)), int(match.group(3)))
                except ValueError:
                    pass
            amount_match = re.findall(r'(\d+[.,]\d{2})', text)
            if amount_match and not intake.detected_amount:
                intake.detected_amount = float(
                    amount_match[-1].replace(',', '.'))
        return True

    def action_create_bill(self):
        for intake in self:
            if intake.state != 'new':
                continue
            if not intake.partner_id:
                raise UserError(_('Set the supplier before creating the bill.'))
            account = self.env['account.account'].search([
                ('company_ids', 'in', intake.company_id.id),
                ('account_type', 'like', 'expense')], limit=1)
            if not account:
                raise UserError(_('No expense account found for the company.'))
            bill = self.env['account.move'].with_company(intake.company_id).create({
                'move_type': 'in_invoice',
                'partner_id': intake.partner_id.id,
                'company_id': intake.company_id.id,
                'invoice_date': intake.invoice_date or fields.Date.context_today(intake),
                'ref': intake.document_name or intake.name,
                'invoice_line_ids': [Command.create({
                    'name': intake.document_name or intake.subject or intake.name,
                    'account_id': account.id,
                    'quantity': 1.0,
                    'price_unit': intake.detected_amount,
                    'tax_ids': [(6, 0, [])],
                })],
            })
            if intake.document:
                data = intake.document
                if isinstance(data, (bytes, bytearray)):
                    try:
                        data = base64.b64decode(bytes(data), validate=True)
                    except Exception:
                        data = bytes(data)
                elif isinstance(data, str):
                    try:
                        data = base64.b64decode(data, validate=True)
                    except Exception:
                        data = data.encode()
                self.env['ir.attachment'].create({
                    'name': intake.document_name or 'intake-document',
                    'res_model': 'account.move',
                    'res_id': bill.id,
                    'raw': BinaryBytes(data, filename=intake.document_name or 'intake-document'),
                })
            intake.write({'invoice_id': bill.id, 'state': 'processed'})
        return True

    def action_discard(self):
        self.write({'state': 'discarded'})
        return True
