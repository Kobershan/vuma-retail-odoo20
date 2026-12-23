# -*- coding: utf-8 -*-
"""Repack / bulk-break order: consume source stock and produce output packs."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaRepackOrder(models.Model):
    _name = 'vuma.repack.order'
    _description = 'Repack / Bulk-Break Order'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Repack', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    date = fields.Date(
        string='Date', default=fields.Date.context_today, required=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse', required=True,
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1))
    source_location_id = fields.Many2one(
        'stock.location', string='Source Location', required=True,
        domain="[('usage', '=', 'internal')]",
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1).lot_stock_id)
    dest_location_id = fields.Many2one(
        'stock.location', string='Destination Location', required=True,
        domain="[('usage', '=', 'internal')]",
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1).lot_stock_id)
    source_product_id = fields.Many2one(
        'product.product', string='Bulk / Source Product', required=True)
    source_lot_id = fields.Many2one('stock.lot', string='Source Lot')
    source_qty = fields.Float(string='Source Quantity', required=True, default=1.0)
    output_product_id = fields.Many2one(
        'product.product', string='Finished Pack Product', required=True)
    output_lot_id = fields.Many2one('stock.lot', string='Output Lot')
    expected_output_qty = fields.Float(string='Expected Output Qty', required=True, default=1.0)
    actual_output_qty = fields.Float(string='Actual Output Qty')
    loss_qty = fields.Float(
        string='Loss Qty', compute='_compute_cost', store=True)
    packaging_cost = fields.Monetary(
        string='Packaging Cost', currency_field='currency_id')
    labour_cost = fields.Monetary(
        string='Labour Cost', currency_field='currency_id')
    total_cost = fields.Monetary(
        string='Total Repack Cost', compute='_compute_cost', store=True,
        currency_field='currency_id')
    unit_cost = fields.Monetary(
        string='Output Unit Cost', compute='_compute_cost', store=True,
        currency_field='currency_id')
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Done'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    move_ids = fields.One2many(
        'stock.move', 'vuma_repack_id', string='Stock Moves', readonly=True)
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.repack.order') or _('New')
        return super().create(vals_list)

    @api.depends('source_qty', 'expected_output_qty', 'actual_output_qty',
                 'packaging_cost', 'labour_cost')
    def _compute_cost(self):
        for order in self:
            output = order.actual_output_qty or order.expected_output_qty
            order.loss_qty = max((order.source_qty or 0.0) - (output or 0.0), 0.0)
            order.total_cost = (order.packaging_cost or 0.0) + (order.labour_cost or 0.0)
            order.unit_cost = (order.total_cost / output) if output else 0.0

    def _vuma_production_location(self):
        location = self.env['stock.location'].search([
            ('usage', '=', 'production'),
            ('company_id', '=', self.company_id.id)], limit=1)
        if not location:
            location = self.env['stock.location'].create({
                'name': 'Production',
                'usage': 'production',
                'company_id': self.company_id.id,
            })
        return location

    def _vuma_make_move(self, product, qty, source, dest, lot=None, name=''):
        move = self.env['stock.move'].with_company(self.company_id).create({
            'description_picking': name or self.name,
            'product_id': product.id,
            'product_uom_qty': qty,
            'uom_id': product.uom_id.id,
            'location_id': source.id,
            'location_dest_id': dest.id,
            'company_id': self.company_id.id,
            'vuma_repack_id': self.id,
        })
        move._action_confirm()
        move._action_assign()
        if not move.move_line_ids:
            self.env['stock.move.line'].create({
                'move_id': move.id,
                'product_id': product.id,
                'uom_id': product.uom_id.id,
                'quantity': qty,
                'lot_id': lot.id if lot else False,
                'location_id': source.id,
                'location_dest_id': dest.id,
                'company_id': self.company_id.id,
            })
        else:
            for line in move.move_line_ids:
                line.quantity = qty
                if lot:
                    line.lot_id = lot.id
        move.picked = True
        move._action_done()
        return move

    def action_done(self):
        for order in self:
            if order.state != 'draft':
                raise UserError(_('Only a draft repack order can be completed.'))
            if order.source_qty <= 0:
                raise UserError(_('Source quantity must be positive.'))
            if not order.actual_output_qty:
                order.actual_output_qty = order.expected_output_qty
            production = order._vuma_production_location()
            order._vuma_make_move(
                order.source_product_id, order.source_qty,
                order.source_location_id, production,
                lot=order.source_lot_id,
                name=_('Repack consume %s', order.name))
            order._vuma_make_move(
                order.output_product_id, order.actual_output_qty,
                production, order.dest_location_id,
                lot=order.output_lot_id,
                name=_('Repack produce %s', order.name))
            order.state = 'done'
            self.env['vuma.audit.log'].log(order, 'post', note='Repack completed')
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True


class StockMove(models.Model):
    _inherit = 'stock.move'

    vuma_repack_id = fields.Many2one(
        'vuma.repack.order', string='Repack Order', readonly=True, copy=False)
