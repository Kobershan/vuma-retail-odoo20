# -*- coding: utf-8 -*-
"""Vehicle operating costs and compliance expiry register."""
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


class VumaFleetCost(models.Model):
    _name = 'vuma.fleet.cost'
    _description = 'Fleet Operating Cost'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'amount')

    name = fields.Char(string='Reference', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='Vehicle', required=True, index=True)
    date = fields.Date(
        string='Date', default=fields.Date.context_today, required=True)
    cost_type = fields.Selection(
        [('fuel', 'Fuel'), ('tolls', 'Tolls'), ('fines', 'Traffic Fines'),
         ('insurance', 'Insurance'), ('licence', 'Licence / Registration'),
         ('roadworthy', 'Roadworthy / COF'), ('maintenance', 'Maintenance'),
         ('other', 'Other')],
        string='Cost Type', required=True, default='fuel')
    amount = fields.Monetary(string='Amount', currency_field='currency_id')
    odometer = fields.Float(string='Odometer Reading')
    supplier_id = fields.Many2one('res.partner', string='Supplier / Authority')
    document_ref = fields.Char(string='Document / Reference')
    expiry_date = fields.Date(
        string='Expiry / Next Due', help='Used for licensing, insurance and roadworthy alerts.')
    attachment = fields.Binary(string='Attachment', attachment=True)
    attachment_name = fields.Char(string='File Name')
    state = fields.Selection(
        [('draft', 'Draft'), ('confirmed', 'Confirmed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    notes = fields.Text(string='Notes')

    def action_confirm(self):
        self.write({'state': 'confirmed'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True

    @api.model
    def _cron_vehicle_expiry_alerts(self):
        today = fields.Date.context_today(self)
        records = self.search([
            ('state', '=', 'confirmed'),
            ('expiry_date', '!=', False),
            ('expiry_date', '<=', today + relativedelta(days=30)),
        ])
        if records:
            self.env['vuma.notification'].notify(
                records[:1],
                ['vuma_retail_ops.group_vuma_ops_manager',
                 'vuma_retail_ops.group_vuma_owner'],
                _('Vehicle compliance / renewal due'),
                _('%(count)s vehicle document(s) or renewals expire within 30 days.',
                  count=len(records)))
        return len(records)
