# -*- coding: utf-8 -*-
"""Damaged-goods reports from representatives/drivers and uplift collection."""
import base64
import hashlib

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class VumaDamagePhoto(models.Model):
    _name = 'vuma.damage.photo'
    _description = 'Damaged Goods Photo'
    _order = 'id desc'

    report_id = fields.Many2one('vuma.damage.report', required=True, ondelete='cascade', index=True)
    image = fields.Image(string='Photo', required=True, max_width=1920, max_height=1920)
    caption = fields.Char()
    sha256 = fields.Char(readonly=True)
    captured_on = fields.Datetime(default=fields.Datetime.now)
    captured_by_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    latitude = fields.Float(digits=(10, 7))
    longitude = fields.Float(digits=(10, 7))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('image'):
                raw = vals['image']
                if isinstance(raw, str):
                    raw = raw.split(',', 1)[-1]
                    try:
                        raw = base64.b64decode(raw)
                    except Exception:
                        raw = b''
                vals.setdefault('sha256', hashlib.sha256(raw).hexdigest() if isinstance(raw, bytes) else False)
        return super().create(vals_list)


class VumaDamageLine(models.Model):
    _name = 'vuma.damage.line'
    _description = 'Damaged Goods Line'

    report_id = fields.Many2one('vuma.damage.report', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product', required=True)
    quantity = fields.Float(required=True, default=1.0)
    description = fields.Char(string='Damage Description')
    batch = fields.Char(string='Batch / Lot')

    @api.constrains('quantity')
    def _check_quantity(self):
        if any(line.quantity <= 0 for line in self):
            raise ValidationError(_('Damaged quantity must be greater than zero.'))


class VumaDamageReport(models.Model):
    _name = 'vuma.damage.report'
    _description = 'Damaged Goods Report'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(default=lambda self: _('New'), required=True, readonly=True, copy=False)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, index=True)
    picking_id = fields.Many2one('stock.picking', string='Delivery')
    invoice_id = fields.Many2one('account.move', string='Invoice',
                                 domain="[('move_type','=','out_invoice')]")
    reported_by_id = fields.Many2one('res.users', string='Reported By',
                                     default=lambda self: self.env.user, required=True)
    reporter_type = fields.Selection(
        [('rep', 'Sales Representative'), ('driver', 'Driver'), ('other', 'Other')],
        required=True, default='rep')
    reason = fields.Selection(
        [('transit', 'Damaged in Transit'), ('packaging', 'Packaging Damaged'),
         ('product', 'Product Damaged / Leaking'), ('short', 'Short Delivered'),
         ('other', 'Other')], required=True, default='transit')
    notes = fields.Text()
    line_ids = fields.One2many('vuma.damage.line', 'report_id', string='Damaged Items')
    photo_ids = fields.One2many('vuma.damage.photo', 'report_id', string='Photos')
    photo_count = fields.Integer(compute='_compute_photo_count')
    state = fields.Selection(
        [('draft', 'Draft'), ('submitted', 'Submitted'), ('approved', 'Approved for Uplift'),
         ('rejected', 'Rejected'), ('collected', 'Goods Collected'),
         ('received', 'Received at Warehouse'), ('credited', 'Credit Note Raised'),
         ('closed', 'Closed')],
        default='draft', required=True, tracking=True, index=True, copy=False)
    uplift_id = fields.Many2one('vuma.uplift', string='Uplift', readonly=True, copy=False)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.depends('photo_ids')
    def _compute_photo_count(self):
        for report in self:
            report.photo_count = len(report.photo_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.damage.report') or _('New')
        return super().create(vals_list)

    def _require_photos(self):
        for report in self:
            if not report.photo_ids.filtered('image'):
                raise UserError(_(
                    'At least one photo of the damaged goods is required before '
                    'this report can be submitted or approved.'))

    def add_photo(self, image, caption=False, latitude=0.0, longitude=0.0):
        self.ensure_one()
        if self.state not in ('draft', 'submitted'):
            raise UserError(_('Photos cannot be added after the report is approved.'))
        return self.env['vuma.damage.photo'].create({
            'report_id': self.id, 'image': image, 'caption': caption,
            'latitude': latitude, 'longitude': longitude,
        })

    def action_submit(self):
        for report in self:
            if report.state != 'draft':
                raise UserError(_('Only draft damage reports can be submitted.'))
            if not report.line_ids:
                raise UserError(_('Add at least one damaged item.'))
            report._require_photos()
            report.state = 'submitted'
            report.message_post(body=_('Submitted by %s.', report.reported_by_id.name))
        return True

    def action_approve(self):
        for report in self:
            if report.state != 'submitted':
                raise UserError(_('Only submitted reports can be approved.'))
            report._require_photos()
            if report.uplift_id:
                raise UserError(_('An uplift already exists for this report.'))
            report.state = 'approved'
            uplift = self.env['vuma.uplift'].create({
                'report_id': report.id,
                'partner_id': report.partner_id.id,
                'picking_id': report.picking_id.id or False,
            })
            report.uplift_id = uplift
            report.message_post(body=_('Approved; uplift %s created.', uplift.name))
        return True

    def action_reject(self):
        for report in self:
            if report.state not in ('submitted', 'approved'):
                raise UserError(_('This report cannot be rejected in its current state.'))
            report.state = 'rejected'
        return True


class VumaUplift(models.Model):
    _name = 'vuma.uplift'
    _description = 'Damaged Goods Uplift'
    _inherit = ['mail.thread']
    _order = 'create_date desc, id desc'

    name = fields.Char(default=lambda self: _('New'), required=True, readonly=True, copy=False)
    report_id = fields.Many2one('vuma.damage.report', required=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one('res.partner', required=True)
    picking_id = fields.Many2one('stock.picking', string='Delivery')
    driver_id = fields.Many2one('res.users', string='Driver')
    scheduled_date = fields.Datetime(string='Collection Slot')
    state = fields.Selection(
        [('pending', 'Pending Schedule'), ('scheduled', 'Scheduled'),
         ('collected', 'Collected'), ('received', 'Received at Warehouse'),
         ('cancelled', 'Cancelled')],
        default='pending', required=True, tracking=True, index=True)
    collected_on = fields.Datetime(readonly=True)
    collected_by_id = fields.Many2one('res.users', readonly=True)
    collection_photo = fields.Image(string='Collection Photo', max_width=1920, max_height=1920)
    collection_signature = fields.Image(string='Customer / Driver Signature', attachment=True)
    received_on = fields.Datetime(readonly=True)
    received_by_id = fields.Many2one('res.users', readonly=True)
    notes = fields.Text()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.uplift') or _('New')
        return super().create(vals_list)

    def action_schedule(self, driver_id=None, scheduled_date=None):
        for uplift in self:
            if uplift.state not in ('pending', 'scheduled'):
                raise UserError(_('Only pending uplifts can be scheduled.'))
            driver = self.env['res.users'].browse(driver_id) if driver_id else uplift.driver_id
            if not driver:
                raise UserError(_('Assign a driver to the uplift.'))
            uplift.write({
                'driver_id': driver.id,
                'scheduled_date': scheduled_date or uplift.scheduled_date,
                'state': 'scheduled',
            })
        return True

    def action_collect(self, photo=None, signature=None, notes=None):
        for uplift in self:
            if uplift.state not in ('pending', 'scheduled'):
                raise UserError(_('Only a scheduled uplift can be collected.'))
            photo = photo or uplift.collection_photo
            signature = signature or uplift.collection_signature
            if not photo:
                raise UserError(_('A photo of the collected damaged goods is required.'))
            if not signature:
                raise UserError(_('A signature is required when the goods are collected.'))
            uplift.write({
                'collection_photo': photo,
                'collection_signature': signature,
                'notes': notes or uplift.notes,
                'collected_on': fields.Datetime.now(),
                'collected_by_id': self.env.user.id,
                'state': 'collected',
            })
            uplift.report_id.write({'state': 'collected'})
        return True

    def action_receive(self):
        for uplift in self:
            if uplift.state != 'collected':
                raise UserError(_('Only collected goods can be received into the warehouse.'))
            uplift.write({
                'received_on': fields.Datetime.now(),
                'received_by_id': self.env.user.id,
                'state': 'received',
            })
            uplift.report_id.write({'state': 'received'})
        return True
