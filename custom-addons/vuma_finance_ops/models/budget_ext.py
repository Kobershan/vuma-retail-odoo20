# -*- coding: utf-8 -*-
"""Budget variance threshold, budget variance wizard."""
from odoo import _, api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_budget_variance_threshold = fields.Float(
        string='Budget Variance Alert %', default=10.0)


class VumaBudgetLine(models.Model):
    _inherit = 'vuma.budget.line'

    variance_percent = fields.Float(
        string='Variance %', compute='_compute_variance_flag', store=True)
    variance_alert = fields.Boolean(
        string='Variance Alert', compute='_compute_variance_flag', store=True)

    @api.depends('budget_amount', 'actual_amount',
                 'budget_id.company_id.vuma_budget_variance_threshold')
    def _compute_variance_flag(self):
        for line in self:
            amount = line.budget_amount or 0.0
            if amount:
                pct = (line.variance / abs(amount)) * 100.0
            else:
                pct = 100.0 if line.variance else 0.0
            line.variance_percent = round(pct, 2)
            threshold = line.budget_id.company_id.vuma_budget_variance_threshold or 0.0
            line.variance_alert = abs(pct) >= threshold and threshold > 0


class VumaBudgetVarianceWizard(models.TransientModel):
    _name = 'vuma.budget.variance'
    _description = 'Budget Variance Report'

    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    budget_id = fields.Many2one(
        'vuma.budget', string='Budget',
        domain="[('company_id', '=', company_id)]")
    threshold_percent = fields.Float(
        string='Threshold %', default=lambda self: self.env.company.vuma_budget_variance_threshold)
    line_ids = fields.Many2many(
        'vuma.budget.line', string='Variance Lines', compute='_compute_lines')

    @api.depends('company_id', 'budget_id', 'threshold_percent')
    def _compute_lines(self):
        Line = self.env['vuma.budget.line']
        for wizard in self:
            domain = [('budget_id.company_id', '=', wizard.company_id.id)]
            if wizard.budget_id:
                domain.append(('budget_id', '=', wizard.budget_id.id))
            lines = Line.search(domain)
            lines._compute_actual()
            lines._compute_variance_flag()
            wizard.line_ids = lines.filtered(
                lambda l: abs(l.variance_percent) >= (wizard.threshold_percent or 0.0))
