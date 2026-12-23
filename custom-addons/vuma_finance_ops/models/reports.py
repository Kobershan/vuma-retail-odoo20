# -*- coding: utf-8 -*-
"""FX exposure and GRNI reports."""
from odoo import _, api, fields, models


class VumaFxExposure(models.TransientModel):
    _name = 'vuma.fx.exposure'
    _description = 'Foreign Currency Exposure'

    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    date_to = fields.Date(
        string='As At', default=fields.Date.context_today, required=True)
    line_ids = fields.One2many(
        'vuma.fx.exposure.line', 'wizard_id', string='Exposure')

    def action_compute(self):
        self.ensure_one()
        self.line_ids.unlink()
        company = self.company_id or self.env.company
        lines = self.env['account.move.line'].search([
            ('company_id', '=', company.id),
            ('parent_state', '=', 'posted'),
            ('date', '<=', self.date_to),
            ('currency_id', '!=', company.currency_id.id),
            ('amount_currency', '!=', 0),
        ])
        buckets = {}
        for line in lines:
            bucket = buckets.setdefault(line.currency_id.id, {
                'receivable': 0.0, 'payable': 0.0})
            if line.account_id.account_type == 'asset_receivable':
                bucket['receivable'] += line.amount_currency
            elif line.account_id.account_type == 'liability_payable':
                bucket['payable'] += -line.amount_currency
        for currency_id, data in buckets.items():
            self.env['vuma.fx.exposure.line'].create({
                'wizard_id': self.id,
                'currency_id': currency_id,
                'receivable': round(data['receivable'], 2),
                'payable': round(data['payable'], 2),
                'net': round(data['receivable'] - data['payable'], 2),
            })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaFxExposureLine(models.TransientModel):
    _name = 'vuma.fx.exposure.line'
    _description = 'FX Exposure Line'

    wizard_id = fields.Many2one(
        'vuma.fx.exposure', required=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', string='Currency')
    receivable = fields.Float(string='Receivable')
    payable = fields.Float(string='Payable')
    net = fields.Float(string='Net Exposure')


class VumaGrniReport(models.TransientModel):
    _name = 'vuma.grni.report'
    _description = 'Goods Received Not Invoiced'

    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    date_to = fields.Date(
        string='As At', default=fields.Date.context_today, required=True)
    line_ids = fields.One2many(
        'vuma.grni.line', 'wizard_id', string='GRNI Lines')
    total_amount = fields.Float(string='Total GRNI')

    def action_compute(self):
        self.ensure_one()
        self.line_ids.unlink()
        pols = self.env['purchase.order.line'].search([
            ('company_id', '=', self.company_id.id),
            ('order_id.state', 'in', ('purchase', 'done')),
            ('qty_received', '>', 0),
        ])
        total = 0.0
        for pol in pols:
            received = pol.qty_received or 0.0
            billed = pol.qty_invoiced or 0.0
            unbilled = received - billed
            if unbilled <= 0.0001:
                continue
            amount = round(unbilled * pol.price_unit, 2)
            total += amount
            self.env['vuma.grni.line'].create({
                'wizard_id': self.id,
                'purchase_order_id': pol.order_id.id,
                'partner_id': pol.order_id.partner_id.id,
                'product_id': pol.product_id.id,
                'qty_received': received,
                'qty_billed': billed,
                'unbilled_qty': unbilled,
                'unit_price': pol.price_unit,
                'accrual_amount': amount,
            })
        self.total_amount = round(total, 2)
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaGrniLine(models.TransientModel):
    _name = 'vuma.grni.line'
    _description = 'GRNI Line'

    wizard_id = fields.Many2one(
        'vuma.grni.report', required=True, ondelete='cascade')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order')
    partner_id = fields.Many2one('res.partner', string='Supplier')
    product_id = fields.Many2one('product.product', string='Product')
    qty_received = fields.Float(string='Received')
    qty_billed = fields.Float(string='Billed')
    unbilled_qty = fields.Float(string='Unbilled')
    unit_price = fields.Float(string='Unit Price')
    accrual_amount = fields.Float(string='Accrual')
