# -*- coding: utf-8 -*-
"""Recall / withdrawal workflow."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaRecall(models.Model):
    _name = 'vuma.recall'
    _description = 'Product Recall / Withdrawal'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'risk_level')

    name = fields.Char(string='Recall Reference', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    date = fields.Date(
        string='Recall Date', default=fields.Date.context_today, required=True)
    scope_type = fields.Selection(
        [('lot', 'Specific Lot / Batch'), ('product', 'Product'),
         ('period', 'Production / Receipt Period')],
        string='Scope', required=True, default='lot')
    product_id = fields.Many2one('product.product', string='Product')
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch')
    date_from = fields.Date(string='Period From')
    date_to = fields.Date(string='Period To')
    reason = fields.Text(string='Reason')
    risk_level = fields.Selection(
        [('low', 'Low'), ('medium', 'Medium'), ('high', 'High'),
         ('critical', 'Critical')],
        string='Risk Level', required=True, default='high')
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'),
         ('completed', 'Completed'), ('closed', 'Closed')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.recall.line', 'recall_id', string='Affected Deliveries', copy=False)
    total_affected = fields.Float(
        string='Affected Quantity', compute='_compute_totals', store=True)
    total_recovered = fields.Float(
        string='Recovered Quantity', compute='_compute_totals', store=True)
    recovery_percent = fields.Float(
        string='Recovery %', compute='_compute_totals', store=True)
    notes = fields.Text(string='Notes')

    @api.depends('line_ids.quantity', 'line_ids.recovered_qty')
    def _compute_totals(self):
        for recall in self:
            affected = sum(recall.line_ids.mapped('quantity'))
            recovered = sum(recall.line_ids.mapped('recovered_qty'))
            recall.total_affected = affected
            recall.total_recovered = recovered
            recall.recovery_percent = (
                recovered * 100.0 / affected) if affected else 0.0

    def action_compute_affected(self):
        """Trace completed customer deliveries for the in-scope lots/products."""
        Line = self.env['vuma.recall.line']
        for recall in self:
            recall.line_ids.unlink()
            domain = [
                ('state', '=', 'done'),
                ('picking_code', '=', 'outgoing'),
                ('company_id', '=', recall.company_id.id),
                ('lot_id', '!=', False),
            ]
            if recall.lot_id:
                domain.append(('lot_id', '=', recall.lot_id.id))
            elif recall.product_id:
                domain.append(('product_id', '=', recall.product_id.id))
            if recall.scope_type == 'period':
                if recall.date_from:
                    domain.append(('picking_id.date_done', '>=', recall.date_from))
                if recall.date_to:
                    domain.append(('picking_id.date_done', '<=', recall.date_to))
            if recall.product_id:
                domain.append(('product_id', '=', recall.product_id.id))
            move_lines = self.env['stock.move.line'].search(domain)
            seen = set()
            for ml in move_lines:
                picking = ml.picking_id
                key = (ml.lot_id.id, picking.id, ml.product_id.id)
                if key in seen:
                    continue
                seen.add(key)
                qty = sum(move_lines.filtered(
                    lambda l: (l.lot_id == ml.lot_id and l.picking_id == picking
                               and l.product_id == ml.product_id)).mapped('quantity'))
                Line.create({
                    'recall_id': recall.id,
                    'product_id': ml.product_id.id,
                    'lot_id': ml.lot_id.id,
                    'picking_id': picking.id,
                    'partner_id': picking.partner_id.id,
                    'quantity': qty,
                })
        return True

    def action_activate(self):
        for recall in self:
            if not recall.line_ids:
                raise UserError(_('Compute the affected deliveries before activating the recall.'))
            recall.state = 'active'
            lots = recall.line_ids.mapped('lot_id')
            if recall.lot_id:
                lots |= recall.lot_id
            lots.write({'vuma_qc_state': 'hold'})
            self.env['vuma.notification'].notify(
                recall,
                ['vuma_retail_ops.group_vuma_ops_manager',
                 'vuma_retail_ops.group_vuma_owner'],
                _('Product recall activated'),
                _('Recall %(name)s is active: %(qty).2f units affected across '
                  '%(count)s deliveries.', name=recall.name,
                  qty=recall.total_affected, count=len(recall.line_ids)))
            self.env['vuma.audit.log'].log(recall, 'approve', note='Recall activated')
        return True

    def action_complete(self):
        self.write({'state': 'completed'})
        return True

    def action_close(self):
        self.write({'state': 'closed'})
        return True


class VumaRecallLine(models.Model):
    _name = 'vuma.recall.line'
    _description = 'Recall Affected Delivery'
    _order = 'id'

    recall_id = fields.Many2one(
        'vuma.recall', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Product', required=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch')
    picking_id = fields.Many2one('stock.picking', string='Delivery')
    partner_id = fields.Many2one('res.partner', string='Customer')
    quantity = fields.Float(string='Affected Quantity')
    recovered_qty = fields.Float(string='Recovered Quantity')
    notes = fields.Char(string='Notes')
