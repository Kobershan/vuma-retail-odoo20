# -*- coding: utf-8 -*-
"""Supplier compliance documents and customs declarations."""
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


SUPPLIER_DOC_TYPES = [
    ('bee', 'BEE Certificate'),
    ('tax_clearance', 'SARS Tax Clearance'),
    ('coida', 'COIDA Certificate'),
    ('insurance', 'Insurance / Liability'),
    ('halaal', 'Halaal Certificate'),
    ('kosher', 'Kosher Certificate'),
    ('health_cert', 'Health / Export Certificate'),
    ('import_permit', 'Import Permit'),
    ('other', 'Other'),
]


class VumaSupplierComplianceDoc(models.Model):
    _name = 'vuma.supplier.compliance.doc'
    _description = 'Supplier Compliance Document'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'expiry_date asc, id desc'
    _vuma_audit_fields = ('state', 'expiry_date', 'document_number')

    name = fields.Char(string='Document', required=True)
    partner_id = fields.Many2one(
        'res.partner', string='Supplier', required=True, index=True,
        domain="[('supplier_rank', '>', 0)]")
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    doc_type = fields.Selection(
        SUPPLIER_DOC_TYPES, string='Document Type', required=True,
        default='tax_clearance')
    document_number = fields.Char(string='Number')
    issue_date = fields.Date(string='Issue Date')
    expiry_date = fields.Date(string='Expiry Date', index=True)
    attachment = fields.Binary(string='Copy', attachment=True)
    attachment_name = fields.Char(string='File Name')
    verified_by_id = fields.Many2one('res.users', string='Verified By')
    verified_date = fields.Date(string='Verified On')
    state = fields.Selection(
        [('valid', 'Valid'), ('expiring', 'Expiring Soon'),
         ('expired', 'Expired')],
        string='Status', compute='_compute_state', store=True, index=True)
    last_alert_date = fields.Date(string='Last Alert', readonly=True, copy=False)
    notes = fields.Text(string='Notes')

    @api.depends('expiry_date')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for doc in self:
            if not doc.expiry_date:
                doc.state = 'valid'
            elif doc.expiry_date < today:
                doc.state = 'expired'
            elif doc.expiry_date <= today + relativedelta(days=30):
                doc.state = 'expiring'
            else:
                doc.state = 'valid'

    def action_verify(self):
        self.write({
            'verified_by_id': self.env.user.id,
            'verified_date': fields.Date.context_today(self),
        })
        return True

    @api.model
    def _cron_supplier_document_alerts(self):
        today = fields.Date.context_today(self)
        docs = self.search([
            ('expiry_date', '!=', False),
            ('expiry_date', '<=', today + relativedelta(days=30)),
        ])
        notified = self.browse()
        for doc in docs:
            if doc.last_alert_date == today:
                continue
            doc.message_post(body=_(
                '%(type)s for %(supplier)s expires on %(date)s.',
                type=dict(SUPPLIER_DOC_TYPES).get(doc.doc_type, doc.doc_type),
                supplier=doc.partner_id.name, date=doc.expiry_date))
            doc.last_alert_date = today
            notified |= doc
        if notified:
            self.env['vuma.notification'].notify(
                notified[:1],
                ['vuma_retail_ops.group_vuma_creditors',
                 'vuma_retail_ops.group_vuma_ops_manager',
                 'vuma_retail_ops.group_vuma_owner'],
                _('Supplier compliance documents expiring'),
                _('%(count)s supplier document(s) have expired or expire within 30 days.',
                  count=len(notified)))
        return len(notified)


class VumaCustomsDeclaration(models.Model):
    _name = 'vuma.customs.declaration'
    _description = 'Customs Declaration'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'declaration_date desc, id desc'
    _vuma_audit_fields = ('state', 'bill_of_entry')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    supplier_id = fields.Many2one(
        'res.partner', string='Supplier', domain="[('supplier_rank', '>', 0)]")
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order')
    picking_id = fields.Many2one('stock.picking', string='Receipt')
    clearing_agent_id = fields.Many2one('res.partner', string='Clearing Agent')
    bill_of_entry = fields.Char(string='Bill of Entry / Entry Number', index=True)
    declaration_date = fields.Date(string='Declaration Date')
    customs_value = fields.Monetary(
        string='Customs Value', currency_field='currency_id')
    duty_amount = fields.Monetary(
        string='Customs Duty', currency_field='currency_id')
    vat_amount = fields.Monetary(
        string='Import VAT', currency_field='currency_id')
    agent_fee = fields.Monetary(
        string='Clearing Agent Fee', currency_field='currency_id')
    landed_cost_id = fields.Many2one('stock.landed.cost', string='Landed Cost')
    attachment = fields.Binary(string='Supporting Document', attachment=True)
    attachment_name = fields.Char(string='File Name')
    state = fields.Selection(
        [('draft', 'Draft'), ('submitted', 'Submitted to Customs'),
         ('cleared', 'Cleared'), ('paid', 'Paid'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.customs.declaration') or _('New')
        return super().create(vals_list)

    def action_submit(self):
        self.write({'state': 'submitted'})
        return True

    def action_clear(self):
        self.write({'state': 'cleared'})
        return True

    def action_mark_paid(self):
        self.write({'state': 'paid'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True
