# -*- coding: utf-8 -*-
"""Marketing campaigns, attribution and customer segmentation."""
from odoo import _, api, fields, models


class VumaMarketingCampaign(models.Model):
    _name = 'vuma.marketing.campaign'
    _description = 'Marketing Campaign'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state', 'budget', 'actual_cost')

    name = fields.Char(string='Campaign', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    channel = fields.Selection(
        [('email', 'Email'), ('sms', 'SMS'), ('whatsapp', 'WhatsApp'),
         ('event', 'Event / Activation'), ('print', 'Print'),
         ('digital', 'Digital'), ('radio', 'Radio'), ('other', 'Other')],
        string='Channel', required=True, default='email')
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    budget = fields.Monetary(string='Budget', currency_field='currency_id')
    actual_cost = fields.Monetary(string='Actual Cost', currency_field='currency_id')
    expected_revenue = fields.Monetary(
        string='Expected Revenue', currency_field='currency_id')
    target_segment = fields.Char(string='Target Segment')
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'),
         ('completed', 'Completed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    lead_ids = fields.One2many('crm.lead', 'vuma_campaign_id', string='Leads')
    order_ids = fields.One2many('sale.order', 'vuma_campaign_id', string='Orders')
    lead_count = fields.Integer(compute='_compute_metrics')
    order_count = fields.Integer(compute='_compute_metrics')
    actual_revenue = fields.Monetary(
        string='Actual Revenue', compute='_compute_metrics',
        currency_field='currency_id')
    roi_percent = fields.Float(string='ROI %', compute='_compute_metrics')
    notes = fields.Text(string='Notes')

    @api.depends('lead_ids', 'order_ids.amount_total', 'order_ids.state',
                 'budget', 'actual_cost')
    def _compute_metrics(self):
        for campaign in self:
            campaign.lead_count = len(campaign.lead_ids)
            orders = campaign.order_ids.filtered(
                lambda o: o.state not in ('cancel', 'draft'))
            campaign.order_count = len(orders)
            revenue = sum(orders.mapped('amount_total'))
            campaign.actual_revenue = revenue
            spend = campaign.actual_cost or campaign.budget or 0.0
            campaign.roi_percent = (
                ((revenue - spend) / spend) * 100.0) if spend else 0.0

    def action_activate(self):
        self.write({'state': 'active'})
        return True

    def action_complete(self):
        self.write({'state': 'completed'})
        return True


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    vuma_campaign_id = fields.Many2one(
        'vuma.marketing.campaign', string='Marketing Campaign', index=True)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    vuma_campaign_id = fields.Many2one(
        'vuma.marketing.campaign', string='Marketing Campaign', index=True)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_segment = fields.Selection(
        [('retail', 'Retail'), ('wholesale', 'Wholesale'),
         ('key_account', 'Key Account'), ('prospect', 'Prospect'),
         ('inactive', 'Inactive')],
        string='Segment', index=True)
    vuma_marketing_opt_in = fields.Boolean(
        string='Marketing Consent', help='Customer consented to marketing messages.')
    vuma_opt_in_date = fields.Date(string='Consent Date')
