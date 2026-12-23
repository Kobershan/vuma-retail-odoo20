# -*- coding: utf-8 -*-
"""Treasury facility register."""
from odoo import _, api, fields, models


class VumaTreasuryFacility(models.Model):
    _name = 'vuma.treasury.facility'
    _description = 'Treasury Facility'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'maturity_date asc, id desc'
    _vuma_audit_fields = ('state', 'drawn_amount')

    name = fields.Char(string='Facility', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    facility_type = fields.Selection(
        [('overdraft', 'Overdraft'), ('term_loan', 'Term Loan'),
         ('revolving', 'Revolving Credit Facility'),
         ('lease', 'Asset Finance / Lease'),
         ('other', 'Other')],
        string='Type', required=True, default='overdraft')
    bank_partner_id = fields.Many2one('res.partner', string='Bank')
    limit_amount = fields.Monetary(
        string='Facility Limit', currency_field='currency_id', required=True)
    drawn_amount = fields.Monetary(
        string='Drawn', currency_field='currency_id')
    available_amount = fields.Monetary(
        string='Available', compute='_compute_available', store=True,
        currency_field='currency_id')
    interest_rate = fields.Float(string='Interest Rate %')
    start_date = fields.Date(string='Start Date')
    maturity_date = fields.Date(string='Maturity')
    next_review_date = fields.Date(string='Next Review')
    covenant_notes = fields.Text(string='Covenants / Conditions')
    state = fields.Selection(
        [('active', 'Active'), ('closed', 'Closed')],
        string='Status', default='active', required=True, tracking=True)

    @api.depends('limit_amount', 'drawn_amount')
    def _compute_available(self):
        for facility in self:
            facility.available_amount = (
                (facility.limit_amount or 0.0) - (facility.drawn_amount or 0.0))

    def action_close(self):
        self.write({'state': 'closed'})
        return True
