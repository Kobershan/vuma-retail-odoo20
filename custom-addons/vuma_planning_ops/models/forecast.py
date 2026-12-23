# -*- coding: utf-8 -*-
"""Demand forecast from historical outbound moves."""
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaDemandForecast(models.Model):
    _name = 'vuma.demand.forecast'
    _description = 'Demand Forecast'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Forecast', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse', required=True,
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1))
    date_from = fields.Date(string='Forecast From', required=True)
    date_to = fields.Date(string='Forecast To', required=True)
    lookback_days = fields.Integer(string='Lookback Days', default=90, required=True)
    method = fields.Selection(
        [('average', 'Simple Average'), ('weighted', 'Weighted (recent twice)')],
        string='Method', default='weighted', required=True)
    seasonality_factor = fields.Float(string='Seasonality Factor', default=1.0)
    state = fields.Selection(
        [('draft', 'Draft'), ('computed', 'Computed'),
         ('approved', 'Approved'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.demand.forecast.line', 'forecast_id', string='Forecast Lines', copy=True)
    total_forecast_qty = fields.Float(
        string='Total Forecast Qty', compute='_compute_totals', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.demand.forecast') or _('New')
        return super().create(vals_list)

    @api.depends('line_ids.forecast_qty')
    def _compute_totals(self):
        for forecast in self:
            forecast.total_forecast_qty = sum(
                forecast.line_ids.mapped('forecast_qty'))

    def action_compute(self):
        for forecast in self:
            if forecast.state not in ('draft', 'computed'):
                raise UserError(_('Only a draft forecast can be recomputed.'))
            if not forecast.warehouse_id:
                raise UserError(_('Select a warehouse for the forecast.'))
            forecast.line_ids.unlink()
            lookback_start = forecast.date_from - timedelta(
                days=forecast.lookback_days or 90)
            horizon_days = max((forecast.date_to - forecast.date_from).days + 1, 1)
            recent_start = forecast.date_from - timedelta(days=30)
            domain = [
                ('state', '=', 'done'),
                ('picking_code', '=', 'outgoing'),
                ('company_id', '=', forecast.company_id.id),
                ('date', '>=', lookback_start),
                ('date', '<', forecast.date_from),
                ('location_id', 'child_of', forecast.warehouse_id.lot_stock_id.id),
            ]
            move_lines = self.env['stock.move.line'].search(domain)
            totals = {}
            recent = {}
            for ml in move_lines:
                qty = ml.quantity_product_uom or 0.0
                key = ml.product_id.id
                totals[key] = totals.get(key, 0.0) + qty
                line_date = ml.date.date() if ml.date else forecast.date_from
                if line_date >= recent_start:
                    recent[key] = recent.get(key, 0.0) + qty
            for product_id, qty in totals.items():
                if qty <= 0:
                    continue
                avg_daily = qty / max(forecast.lookback_days or 90, 1)
                if forecast.method == 'weighted':
                    recent_qty = recent.get(product_id, 0.0)
                    older_qty = max(qty - recent_qty, 0.0)
                    weighted_total = recent_qty * 2.0 + older_qty
                    weighted_days = min(len(horizon_days), 30) * 0
                    # Recent window is 30 days weighted double; the rest normal.
                    recent_days = min(30, forecast.lookback_days or 90)
                    older_days = max((forecast.lookback_days or 90) - recent_days, 0)
                    denom = recent_days * 2.0 + older_days
                    avg_daily = weighted_total / denom if denom else avg_daily
                forecast_qty = round(
                    avg_daily * horizon_days * (forecast.seasonality_factor or 1.0), 2)
                self.env['vuma.demand.forecast.line'].create({
                    'forecast_id': forecast.id,
                    'product_id': product_id,
                    'historical_qty': round(qty, 2),
                    'avg_daily': round(avg_daily, 3),
                    'seasonality_factor': forecast.seasonality_factor,
                    'forecast_qty': forecast_qty,
                })
            forecast.state = 'computed'
            self.env['vuma.audit.log'].log(forecast, 'post', note='Forecast computed')
        return True

    def action_approve(self):
        for forecast in self:
            if forecast.state != 'computed':
                raise UserError(_('Compute the forecast before approving it.'))
            forecast.state = 'approved'
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True


class VumaDemandForecastLine(models.Model):
    _name = 'vuma.demand.forecast.line'
    _description = 'Demand Forecast Line'
    _order = 'forecast_id, id'

    forecast_id = fields.Many2one(
        'vuma.demand.forecast', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Product', required=True)
    historical_qty = fields.Float(string='Historical Qty')
    avg_daily = fields.Float(string='Avg Daily')
    seasonality_factor = fields.Float(string='Seasonality', default=1.0)
    forecast_qty = fields.Float(string='Forecast Qty')
