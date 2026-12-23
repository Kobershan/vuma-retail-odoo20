# -*- coding: utf-8 -*-
"""Service tickets, customer assets, service jobs and RMA."""
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


TICKET_CATEGORIES = [
    ('complaint', 'Complaint'),
    ('query', 'Query'),
    ('repair', 'Repair'),
    ('return', 'Return'),
    ('warranty', 'Warranty'),
    ('other', 'Other'),
]

ASSET_TYPES = [
    ('fridge', 'Fridge / Cooler'),
    ('freezer', 'Freezer'),
    ('shelving', 'Shelving / Rack'),
    ('stand', 'Display Stand'),
    ('container', 'Container / Pallet'),
    ('other', 'Other'),
]

JOB_TYPES = [
    ('installation', 'Installation'),
    ('repair', 'Repair'),
    ('maintenance', 'Preventive Maintenance'),
    ('inspection', 'Inspection'),
    ('recovery', 'Recovery'),
]

RMA_DISPOSITIONS = [
    ('restock', 'Restock'),
    ('quarantine', 'Quarantine'),
    ('scrap', 'Scrap'),
    ('credit', 'Credit Only'),
]


class VumaServiceTicket(models.Model):
    _name = 'vuma.service.ticket'
    _description = 'Customer Service Ticket'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'priority desc, create_date desc'
    _vuma_audit_fields = ('state', 'priority', 'assigned_id')

    name = fields.Char(
        string='Ticket', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True)
    channel = fields.Selection(
        [('phone', 'Phone'), ('email', 'Email'), ('whatsapp', 'WhatsApp'),
         ('portal', 'Portal'), ('visit', 'Walk-in'), ('rep', 'Sales Rep')],
        string='Channel', required=True, default='phone')
    category = fields.Selection(
        TICKET_CATEGORIES, string='Category', required=True, default='query')
    priority = fields.Selection(
        [('0', 'Low'), ('1', 'Medium'), ('2', 'High'), ('3', 'Urgent')],
        string='Priority', default='1', required=True, tracking=True)
    subject = fields.Char(string='Subject', required=True)
    description = fields.Text(string='Description')
    assigned_id = fields.Many2one(
        'res.users', string='Assigned To', default=lambda self: self.env.user)
    date_open = fields.Datetime(
        string='Opened', default=fields.Datetime.now, required=True)
    sla_due = fields.Datetime(string='SLA Due', readonly=True, copy=False)
    resolved_date = fields.Datetime(string='Resolved On', readonly=True, copy=False)
    sla_breached = fields.Boolean(
        string='SLA Breached', compute='_compute_sla_breached')
    state = fields.Selection(
        [('new', 'New'), ('in_progress', 'In Progress'),
         ('waiting', 'Waiting on Customer'), ('resolved', 'Resolved'),
         ('closed', 'Closed'), ('cancelled', 'Cancelled')],
        string='Status', default='new', required=True, tracking=True)
    resolution = fields.Text(string='Resolution')
    invoice_id = fields.Many2one('account.move', string='Invoice')
    picking_id = fields.Many2one('stock.picking', string='Delivery / Return')
    asset_id = fields.Many2one('vuma.customer.asset', string='Customer Asset')
    job_ids = fields.One2many('vuma.service.job', 'ticket_id', string='Service Jobs')
    rma_ids = fields.One2many('vuma.rma', 'ticket_id', string='RMAs')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.service.ticket') or _('New')
            if not vals.get('sla_due'):
                priority = vals.get('priority', '1')
                hours = {'0': 72, '1': 48, '2': 24, '3': 4}.get(priority, 48)
                vals['sla_due'] = fields.Datetime.now() + timedelta(hours=hours)
        return super().create(vals_list)

    @api.depends('sla_due', 'resolved_date', 'state')
    def _compute_sla_breached(self):
        now = fields.Datetime.now()
        for ticket in self:
            if ticket.state in ('resolved', 'closed', 'cancelled'):
                ticket.sla_breached = bool(
                    ticket.sla_due and ticket.resolved_date
                    and ticket.resolved_date > ticket.sla_due)
            else:
                ticket.sla_breached = bool(ticket.sla_due and ticket.sla_due < now)

    def action_start(self):
        self.write({'state': 'in_progress'})
        return True

    def action_wait(self):
        self.write({'state': 'waiting'})
        return True

    def action_resolve(self):
        for ticket in self:
            if not ticket.resolution:
                raise UserError(_('Record a resolution before resolving the ticket.'))
            ticket.write({
                'state': 'resolved',
                'resolved_date': fields.Datetime.now(),
            })
            self.env['vuma.audit.log'].log(ticket, 'post', note='Ticket resolved')
        return True

    def action_close(self):
        self.write({'state': 'closed'})
        return True


class VumaCustomerAsset(models.Model):
    _name = 'vuma.customer.asset'
    _description = 'Customer Asset'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'name'
    _vuma_audit_fields = ('state', 'location_address')

    name = fields.Char(
        string='Asset', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True)
    asset_type = fields.Selection(
        ASSET_TYPES, string='Asset Type', required=True, default='fridge')
    serial_number = fields.Char(string='Serial Number', index=True)
    brand = fields.Char(string='Brand / Model')
    installed_date = fields.Date(string='Installed On')
    location_address = fields.Text(string='Location / Address')
    warranty_start = fields.Date(string='Warranty Start')
    warranty_end = fields.Date(string='Warranty End')
    warranty_expired = fields.Boolean(
        string='Warranty Expired', compute='_compute_warranty_expired')
    state = fields.Selection(
        [('active', 'Active'), ('in_repair', 'In Repair'),
         ('recovered', 'Recovered'), ('retired', 'Retired')],
        string='Status', default='active', required=True, tracking=True)
    recovered_date = fields.Date(string='Recovered On', readonly=True)
    ticket_ids = fields.One2many('vuma.service.ticket', 'asset_id', string='Tickets')
    job_ids = fields.One2many('vuma.service.job', 'asset_id', string='Service Jobs')
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.customer.asset') or _('New')
        return super().create(vals_list)

    @api.depends('warranty_end')
    def _compute_warranty_expired(self):
        today = fields.Date.context_today(self)
        for asset in self:
            asset.warranty_expired = bool(
                asset.warranty_end and asset.warranty_end < today)

    def action_recover(self):
        self.write({
            'state': 'recovered',
            'recovered_date': fields.Date.context_today(self),
        })
        self.env['vuma.audit.log'].log(self, 'override', note='Asset recovered')
        return True


class VumaServiceJob(models.Model):
    _name = 'vuma.service.job'
    _description = 'Service / Repair Job'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'scheduled_date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Job', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    ticket_id = fields.Many2one('vuma.service.ticket', string='Ticket')
    asset_id = fields.Many2one('vuma.customer.asset', string='Asset', required=True)
    partner_id = fields.Many2one(
        related='asset_id.partner_id', string='Customer', store=True, readonly=True)
    job_type = fields.Selection(
        JOB_TYPES, string='Job Type', required=True, default='repair')
    technician_id = fields.Many2one(
        'res.users', string='Technician', default=lambda self: self.env.user)
    scheduled_date = fields.Date(string='Scheduled For')
    date_done = fields.Date(string='Completed On')
    description = fields.Text(string='Work Description')
    diagnosis = fields.Text(string='Diagnosis')
    parts_used = fields.Text(string='Parts Used')
    labour_hours = fields.Float(string='Labour Hours')
    hourly_rate = fields.Monetary(string='Hourly Rate', currency_field='currency_id')
    parts_cost = fields.Monetary(string='Parts Cost', currency_field='currency_id')
    labour_cost = fields.Monetary(
        string='Labour Cost', compute='_compute_cost', store=True,
        currency_field='currency_id')
    total_cost = fields.Monetary(
        string='Total Cost', compute='_compute_cost', store=True,
        currency_field='currency_id')
    under_warranty = fields.Boolean(string='Under Warranty')
    billable = fields.Boolean(string='Billable', default=True)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('scheduled', 'Scheduled'),
         ('in_progress', 'In Progress'), ('done', 'Done'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    invoice_id = fields.Many2one('account.move', string='Invoice')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.service.job') or _('New')
        return super().create(vals_list)

    @api.depends('labour_hours', 'hourly_rate', 'parts_cost')
    def _compute_cost(self):
        for job in self:
            job.labour_cost = (job.labour_hours or 0.0) * (job.hourly_rate or 0.0)
            job.total_cost = job.labour_cost + (job.parts_cost or 0.0)

    def action_schedule(self):
        self.write({'state': 'scheduled'})
        return True

    def action_start(self):
        self.write({'state': 'in_progress'})
        if self.asset_id:
            self.asset_id.state = 'in_repair'
        return True

    def action_done(self):
        for job in self:
            if not job.diagnosis:
                raise UserError(_('Record a diagnosis before completing the job.'))
            job.write({
                'state': 'done',
                'date_done': fields.Date.context_today(job),
            })
            if job.asset_id:
                job.asset_id.state = 'active'
            self.env['vuma.audit.log'].log(job, 'post', note='Service job done')
        return True


class VumaRma(models.Model):
    _name = 'vuma.rma'
    _description = 'Return Material Authorisation'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'request_date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='RMA', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True)
    invoice_id = fields.Many2one('account.move', string='Invoice', domain="[('move_type','=','out_invoice'),('partner_id','=',partner_id)]")
    picking_id = fields.Many2one('stock.picking', string='Delivery')
    ticket_id = fields.Many2one('vuma.service.ticket', string='Ticket')
    reason = fields.Selection(
        [('damaged', 'Damaged'), ('wrong_item', 'Wrong Item'),
         ('quality', 'Quality Issue'), ('overstock', 'Overstock'),
         ('warranty', 'Warranty'), ('other', 'Other')],
        string='Reason', required=True, default='damaged')
    description = fields.Text(string='Description')
    request_date = fields.Date(
        string='Requested On', default=fields.Date.context_today, required=True)
    received_date = fields.Date(string='Received On')
    inspected_by_id = fields.Many2one('res.users', string='Inspected By')
    line_ids = fields.One2many('vuma.rma.line', 'rma_id', string='Return Lines', copy=True)
    credit_note_id = fields.Many2one(
        'account.move', string='Credit Note', readonly=True, copy=False)
    state = fields.Selection(
        [('draft', 'Draft'), ('submitted', 'Submitted'), ('approved', 'Approved'),
         ('rejected', 'Rejected'), ('received', 'Received'),
         ('inspected', 'Inspected'), ('credited', 'Credited'),
         ('closed', 'Closed')],
        string='Status', default='draft', required=True, tracking=True)
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.rma') or _('New')
        return super().create(vals_list)

    def action_submit(self):
        self.write({'state': 'submitted'})
        return True

    def action_approve(self):
        self.write({'state': 'approved'})
        return True

    def action_reject(self):
        self.write({'state': 'rejected'})
        return True

    def action_receive(self):
        for rma in self:
            rma.write({
                'state': 'received',
                'received_date': fields.Date.context_today(rma),
            })
            for line in rma.line_ids:
                line.received_qty = line.quantity
                line.lot_id = line.lot_id or line.move_line_lot_id
        return True

    def action_inspect(self):
        self.write({
            'state': 'inspected',
            'inspected_by_id': self.env.user.id,
        })
        return True

    def action_create_credit_note(self):
        for rma in self:
            if rma.credit_note_id:
                continue
            if not rma.line_ids:
                raise UserError(_('Add return lines before creating a credit note.'))
            lines = []
            for line in rma.line_ids:
                if not line.credit_amount:
                    continue
                lines.append(Command.create({
                    'product_id': line.product_id.id,
                    'name': line.product_id.display_name,
                    'quantity': line.quantity,
                    'price_unit': line.credit_amount / line.quantity if line.quantity else 0.0,
                    'tax_ids': [(6, 0, [])],
                }))
            if not lines:
                raise UserError(_('Return lines have no credit value.'))
            move = self.env['account.move'].with_company(rma.company_id).create({
                'move_type': 'out_refund',
                'partner_id': rma.partner_id.id,
                'company_id': rma.company_id.id,
                'invoice_origin': rma.name,
                'invoice_date': fields.Date.context_today(rma),
                'invoice_line_ids': lines,
            })
            move.action_post()
            rma.write({'credit_note_id': move.id, 'state': 'credited'})
            self.env['vuma.audit.log'].log(
                rma, 'post', note='RMA credit note %s' % move.name)
        return True

    def action_close(self):
        self.write({'state': 'closed'})
        return True


class VumaRmaLine(models.Model):
    _name = 'vuma.rma.line'
    _description = 'RMA Line'
    _order = 'id'

    rma_id = fields.Many2one(
        'vuma.rma', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='rma_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(
        related='rma_id.company_id.currency_id', readonly=True)
    product_id = fields.Many2one('product.product', string='Product', required=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch')
    move_line_lot_id = fields.Many2one('stock.lot', string='Delivered Lot')
    quantity = fields.Float(string='Return Quantity', default=1.0)
    received_qty = fields.Float(string='Received Quantity')
    disposition = fields.Selection(
        RMA_DISPOSITIONS, string='Disposition', default='restock')
    credit_amount = fields.Monetary(
        string='Credit Value', currency_field='currency_id')
    notes = fields.Char(string='Notes')
