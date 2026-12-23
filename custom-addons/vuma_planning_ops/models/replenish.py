# -*- coding: utf-8 -*-
"""Replenishment proposals: purchase orders and store/warehouse transfers."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaReplenishmentRun(models.Model):
    _name = 'vuma.replenishment.run'
    _description = 'Replenishment Run'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Run', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Destination Warehouse', required=True,
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1))
    source_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Source Warehouse',
        domain="[('company_id', '=', company_id)]",
        help='Used for transfer lines (DC to store).')
    run_type = fields.Selection(
        [('purchase', 'Purchase'), ('transfer', 'Warehouse Transfer'),
         ('mixed', 'Mixed')],
        string='Type', required=True, default='purchase')
    forecast_id = fields.Many2one(
        'vuma.demand.forecast', string='Forecast',
        domain="[('company_id', '=', company_id)]")
    date = fields.Date(
        string='Run Date', default=fields.Date.context_today, required=True)
    safety_factor = fields.Float(string='Safety Stock Factor', default=1.0)
    state = fields.Selection(
        [('draft', 'Draft'), ('proposed', 'Proposed'),
         ('approved', 'Approved'), ('ordered', 'Orders Created'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.replenishment.line', 'run_id', string='Proposals', copy=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.replenishment.run') or _('New')
        return super().create(vals_list)

    def _vuma_incoming_qty(self, product, warehouse):
        moves = self.env['stock.move'].search([
            ('product_id', '=', product.id),
            ('company_id', '=', self.company_id.id),
            ('state', 'in', ('confirmed', 'waiting', 'assigned', 'partially_available')),
            ('location_dest_id', 'child_of', warehouse.lot_stock_id.id),
        ])
        return sum(moves.mapped('product_qty'))

    def _vuma_recent_daily(self, product, warehouse):
        start = self.date - timedelta(days=90)
        lines = self.env['stock.move.line'].search([
            ('state', '=', 'done'), ('picking_code', '=', 'outgoing'),
            ('company_id', '=', self.company_id.id),
            ('product_id', '=', product.id),
            ('date', '>=', start),
            ('date', '<', self.date),
            ('location_id', 'child_of', warehouse.lot_stock_id.id),
        ])
        return sum(lines.mapped('quantity_product_uom')) / 90.0

    def action_propose(self):
        for run in self:
            if run.state != 'draft':
                raise UserError(_('Only a draft replenishment run can be proposed.'))
            if run.run_type == 'transfer' and not run.source_warehouse_id:
                raise UserError(_('Choose a source warehouse for a transfer run.'))
            run.line_ids.unlink()
            warehouse = run.warehouse_id
            Orderpoint = self.env['stock.warehouse.orderpoint']
            products = self.env['product.product']
            orderpoints = Orderpoint.search([
                ('company_id', '=', run.company_id.id),
                ('warehouse_id', '=', warehouse.id),
            ])
            products |= orderpoints.mapped('product_id')
            forecast_lines = {}
            if run.forecast_id and run.forecast_id.state == 'approved':
                forecast_lines = {
                    l.product_id.id: l for l in run.forecast_id.line_ids}
                products |= run.forecast_id.line_ids.mapped('product_id')
            products = products.filtered(lambda p: p.type == 'consu' and p.is_storable)
            for product in products:
                op = orderpoints.filtered(lambda o: o.product_id == product)[:1]
                fl = forecast_lines.get(product.id)
                quants = self.env['stock.quant'].search([
                    ('product_id', '=', product.id),
                    ('company_id', '=', run.company_id.id),
                    ('location_id', 'child_of', warehouse.lot_stock_id.id),
                ])
                on_hand = sum(quants.mapped('quantity'))
                incoming = run._vuma_incoming_qty(product, warehouse)
                seller = product.seller_ids[:1]
                lead_time = seller.delay or 7
                avg_daily = fl.avg_daily if fl else run._vuma_recent_daily(product, warehouse)
                demand = fl.forecast_qty if fl else avg_daily * lead_time
                safety = avg_daily * lead_time * (run.safety_factor or 1.0)
                if op:
                    suggested = max(
                        op.product_max_qty - on_hand - incoming,
                        demand + safety - on_hand - incoming)
                else:
                    suggested = demand + safety - on_hand - incoming
                if suggested <= 0:
                    continue
                suggested = round(suggested, 2)
                route_type = 'purchase'
                if run.run_type == 'transfer':
                    route_type = 'transfer'
                elif run.run_type == 'mixed' and not seller:
                    route_type = 'transfer'
                if route_type == 'transfer' and not run.source_warehouse_id:
                    route_type = 'purchase'
                self.env['vuma.replenishment.line'].create({
                    'run_id': run.id,
                    'product_id': product.id,
                    'on_hand': on_hand,
                    'incoming_qty': incoming,
                    'avg_daily': avg_daily,
                    'lead_time_days': lead_time,
                    'safety_stock': round(safety, 2),
                    'suggested_qty': suggested,
                    'route_type': route_type,
                    'supplier_id': seller.partner_id.id or False,
                    'unit_cost': seller.price if seller else product.standard_price,
                })
            run.state = 'proposed'
        return True

    def action_approve(self):
        for run in self:
            if run.state != 'proposed':
                raise UserError(_('Only a proposed replenishment run can be approved.'))
            run.state = 'approved'
        return True

    def action_create_orders(self):
        for run in self:
            if run.state != 'approved':
                raise UserError(_('Approve the replenishment run before creating orders.'))
            purchase_lines = run.line_ids.filtered(
                lambda l: l.route_type == 'purchase' and not l.purchase_order_id)
            transfer_lines = run.line_ids.filtered(
                lambda l: l.route_type == 'transfer' and not l.picking_id)
            by_supplier = {}
            for line in purchase_lines:
                by_supplier.setdefault(line.supplier_id.id, line.browse())
                by_supplier[line.supplier_id.id] |= line
            for supplier_id, lines in by_supplier.items():
                if not supplier_id:
                    raise UserError(_(
                        'Line for %s has no supplier. Set a vendor on the product.',
                        lines[0].product_id.display_name))
                po = self.env['purchase.order'].with_company(run.company_id).create({
                    'partner_id': supplier_id,
                    'company_id': run.company_id.id,
                    'origin': run.name,
                    'order_line': [
                        (0, 0, {
                            'product_id': line.product_id.id,
                            'product_qty': line.suggested_qty,
                            'price_unit': line.unit_cost or line.product_id.standard_price,
                            'date_planned': fields.Datetime.now() + timedelta(
                                days=line.lead_time_days or 7),
                            'name': line.product_id.display_name,
                        }) for line in lines
                    ],
                })
                lines.write({'purchase_order_id': po.id})
            if transfer_lines:
                src = run.source_warehouse_id
                if not src:
                    raise UserError(_('Choose a source warehouse for transfer lines.'))
                picking_type = self.env['stock.picking.type'].search([
                    ('code', '=', 'internal'),
                    ('warehouse_id', '=', src.id)], limit=1)
                if not picking_type:
                    picking_type = self.env['stock.picking.type'].search([
                        ('code', '=', 'internal'),
                        ('company_id', '=', run.company_id.id)], limit=1)
                picking = self.env['stock.picking'].with_company(run.company_id).create({
                    'picking_type_id': picking_type.id,
                    'company_id': run.company_id.id,
                    'location_id': src.lot_stock_id.id,
                    'location_dest_id': run.warehouse_id.lot_stock_id.id,
                    'origin': run.name,
                    'move_ids': [
                        (0, 0, {
                            'description_picking': line.product_id.display_name,
                            'product_id': line.product_id.id,
                            'product_uom_qty': line.suggested_qty,
                            'uom_id': line.product_id.uom_id.id,
                            'location_id': src.lot_stock_id.id,
                            'location_dest_id': run.warehouse_id.lot_stock_id.id,
                        }) for line in transfer_lines
                    ],
                })
                transfer_lines.write({'picking_id': picking.id})
            run.state = 'ordered'
            self.env['vuma.audit.log'].log(run, 'post', note='Replenishment orders created')
        return True


class VumaReplenishmentLine(models.Model):
    _name = 'vuma.replenishment.line'
    _description = 'Replenishment Proposal Line'
    _order = 'id'

    run_id = fields.Many2one(
        'vuma.replenishment.run', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='run_id.company_id', store=True, readonly=True)
    product_id = fields.Many2one('product.product', string='Product', required=True)
    on_hand = fields.Float(string='On Hand')
    incoming_qty = fields.Float(string='Incoming')
    avg_daily = fields.Float(string='Avg Daily')
    lead_time_days = fields.Float(string='Lead Time (days)')
    safety_stock = fields.Float(string='Safety Stock')
    suggested_qty = fields.Float(string='Suggested Qty')
    route_type = fields.Selection(
        [('purchase', 'Purchase'), ('transfer', 'Transfer')],
        string='Route', default='purchase', required=True)
    supplier_id = fields.Many2one('res.partner', string='Supplier')
    unit_cost = fields.Float(string='Unit Cost')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)
    picking_id = fields.Many2one('stock.picking', string='Transfer', readonly=True)
