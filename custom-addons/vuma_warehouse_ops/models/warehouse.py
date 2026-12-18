# -*- coding: utf-8 -*-
"""Receiving damage evidence, supplier returns and credit/refund requests."""
import base64

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ResPartnerSupplierBasis(models.Model):
    _inherit = 'res.partner'

    vuma_supplier_payment_basis = fields.Selection(
        [('account', 'Account Supplier'), ('cash', 'Cash Supplier')],
        string='Supplier Payment Basis', default='account', tracking=True,
        help='Account suppliers are credited on their account. Cash suppliers '
             'are refunded in cash when damaged goods are returned.')


class VumaReceiptIssue(models.Model):
    _name = 'vuma.receipt.issue'
    _description = 'Goods Receiving Issue / Damaged Goods'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'create_date desc, id desc'
    _vuma_audit_fields = ('state', 'damaged_qty', 'resolution_type')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    picking_id = fields.Many2one(
        'stock.picking', string='Goods Receipt', required=True,
        ondelete='cascade', index=True, tracking=True)
    move_id = fields.Many2one(
        'stock.move', string='Receipt Line', index=True)
    purchase_id = fields.Many2one(
        'purchase.order', string='Purchase Order', related='picking_id.purchase_id',
        store=True, readonly=True, index=True)
    partner_id = fields.Many2one(
        'res.partner', string='Supplier', related='picking_id.partner_id',
        store=True, readonly=True, index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', related='picking_id.company_id',
        store=True, readonly=True, index=True)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True, index=True)
    uom_id = fields.Many2one(
        'uom.uom', string='Unit', required=True)
    damaged_qty = fields.Float(
        string='Damaged Qty', digits='Product Unit of Measure', required=True)
    short_qty = fields.Float(
        string='Short Qty', digits='Product Unit of Measure')
    reason = fields.Char(string='Damage / Rejection Reason', required=True)
    notes = fields.Text(string='Notes')
    disposition = fields.Selection(
        [('quarantine', 'Quarantine'), ('return', 'Return To Supplier'),
         ('scrap', 'Scrap')],
        string='Disposition', default='quarantine', required=True)
    photo_ids = fields.Many2many(
        'ir.attachment', 'vuma_receipt_issue_photo_rel', 'issue_id',
        'attachment_id', string='Damage Photos')
    photo_count = fields.Integer(compute='_compute_photo_count')
    state = fields.Selection(
        [('draft', 'Draft'), ('submitted', 'Submitted'),
         ('return_pending', 'Return Pending'), ('returned', 'Returned'),
         ('completed', 'Completed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True, index=True)
    resolution_type = fields.Selection(
        [('credit', 'Request Credit'), ('refund', 'Request Refund')],
        string='Resolution', compute='_compute_resolution_type', store=True,
        readonly=True)
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True)
    unit_price = fields.Monetary(
        string='Unit Price', currency_field='currency_id')
    amount = fields.Monetary(
        string='Claim Amount', compute='_compute_amount', store=True,
        currency_field='currency_id')
    quarantine_location_id = fields.Many2one(
        'stock.location', string='Quarantine Location', readonly=True, copy=False)
    quarantine_picking_id = fields.Many2one(
        'stock.picking', string='Quarantine Transfer', readonly=True, copy=False)
    return_picking_id = fields.Many2one(
        'stock.picking', string='Supplier Return', readonly=True, copy=False)
    debit_note_id = fields.Many2one(
        'account.move', string='Debit Note', readonly=True, copy=False)
    refund_request_id = fields.Many2one(
        'vuma.supplier.refund.request', string='Refund Request',
        readonly=True, copy=False)
    bill_id = fields.Many2one(
        'account.move', string='Supplier Invoice', index=True,
        domain="[('move_type', '=', 'in_invoice')]")
    submitted_by_id = fields.Many2one(
        'res.users', string='Submitted By', readonly=True, copy=False)
    submitted_date = fields.Datetime(
        string='Submitted On', readonly=True, copy=False)
    completed_by_id = fields.Many2one(
        'res.users', string='Completed By', readonly=True, copy=False)
    completed_date = fields.Datetime(
        string='Completed On', readonly=True, copy=False)

    @api.depends('photo_ids')
    def _compute_photo_count(self):
        for issue in self:
            issue.photo_count = len(issue.photo_ids)

    @api.depends('partner_id.vuma_supplier_payment_basis')
    def _compute_resolution_type(self):
        for issue in self:
            basis = issue.partner_id.vuma_supplier_payment_basis or 'account'
            issue.resolution_type = 'refund' if basis == 'cash' else 'credit'

    @api.depends('damaged_qty', 'unit_price')
    def _compute_amount(self):
        for issue in self:
            issue.amount = (issue.damaged_qty or 0.0) * (issue.unit_price or 0.0)

    @api.constrains('damaged_qty', 'short_qty')
    def _check_quantities(self):
        for issue in self:
            if issue.damaged_qty < 0 or issue.short_qty < 0:
                raise ValidationError(_('Quantities cannot be negative.'))
            if issue.damaged_qty <= 0 and issue.short_qty <= 0:
                raise ValidationError(_('Enter a damaged or short quantity.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.receipt.issue') or _('New')
            if not vals.get('uom_id') and vals.get('move_id'):
                move = self.env['stock.move'].browse(vals['move_id'])
                vals['uom_id'] = move.uom_id.id
                vals.setdefault('product_id', move.product_id.id)
                vals.setdefault('unit_price', move.price_unit or
                                move.product_id.standard_price)
            if not vals.get('uom_id') and vals.get('product_id'):
                product = self.env['product.product'].browse(vals['product_id'])
                vals['uom_id'] = product.uom_id.id
                vals.setdefault('unit_price', product.standard_price)
            if vals.get('picking_id') and not vals.get('move_id'):
                picking = self.env['stock.picking'].browse(vals['picking_id'])
                move = picking.move_ids.filtered(
                    lambda m: m.product_id.id == vals.get('product_id'))[:1]
                if move:
                    vals['move_id'] = move.id
                    vals.setdefault('unit_price', move.price_unit or
                                    move.product_id.standard_price)
            if vals.get('picking_id') and not vals.get('bill_id'):
                picking = self.env['stock.picking'].browse(vals['picking_id'])
                purchase = picking.purchase_id
                if purchase and purchase.invoice_ids:
                    vals['bill_id'] = purchase.invoice_ids[:1].id
            vals.setdefault('quarantine_location_id',
                            self._get_quarantine_location(
                                vals.get('picking_id'), vals.get('company_id')).id)
        return super().create(vals_list)

    @api.model
    def _get_quarantine_location(self, picking_id=None, company_id=None):
        company = self.env.company
        warehouse = None
        if picking_id:
            picking = self.env['stock.picking'].browse(picking_id)
            company = picking.company_id or company
            warehouse = picking.picking_type_id.warehouse_id
        elif company_id:
            company = self.env['res.company'].browse(company_id)
        location = self.env['stock.location'].search([
            ('vuma_is_quarantine', '=', True),
            ('company_id', '=', company.id),
        ], limit=1)
        if location:
            return location
        parent = warehouse.lot_stock_id if warehouse else self.env['stock.warehouse'].search(
            [('company_id', '=', company.id)], limit=1).lot_stock_id
        return self.env['stock.location'].create({
            'name': 'Quarantine',
            'usage': 'internal',
            'location_id': parent.id if parent else False,
            'company_id': company.id,
            'vuma_is_quarantine': True,
        })

    # ------------------------------------------------------------- evidence
    def _check_photos(self):
        for issue in self:
            photos = issue.photo_ids.filtered(
                lambda a: (a.mimetype or '').startswith('image/'))
            if not photos:
                raise UserError(_(
                    'At least one damage photo is required on %(name)s before '
                    'it can be submitted.', name=issue.name))

    def action_attach_photo(self, filename, datas):
        """Attach one base64 or raw image to the issue and return attachment."""
        self.ensure_one()
        if isinstance(datas, str):
            raw = base64.b64decode(datas)
        else:
            raw = datas or b''
        if not raw:
            raise UserError(_('The photo is empty.'))
        if len(raw) > 12 * 1024 * 1024:
            raise UserError(_('Each photo must be 12 MB or smaller.'))
        attachment = self.env['ir.attachment'].create({
            'name': filename or 'damage-photo.jpg',
            'datas': base64.b64encode(raw),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'image/jpeg',
        })
        self.photo_ids = [Command.link(attachment.id)]
        return attachment

    def action_submit(self):
        self._check_photos()
        for issue in self:
            if issue.state != 'draft':
                raise UserError(_('Only a draft issue can be submitted.'))
            if issue.damaged_qty > 0 and issue.move_id:
                issue.move_id.write({
                    'vuma_damaged_qty': (issue.move_id.vuma_damaged_qty or 0.0)
                    + issue.damaged_qty,
                    'vuma_rejection_reason': issue.reason,
                })
            issue.write({
                'state': 'submitted',
                'submitted_by_id': self.env.user.id,
                'submitted_date': fields.Datetime.now(),
            })
            self.env['vuma.audit.log'].log(issue, 'post', note='Submitted')
        return True

    def action_cancel(self):
        for issue in self:
            if issue.state == 'completed':
                raise UserError(_('A completed return cannot be cancelled.'))
            issue.state = 'cancelled'
        return True

    # ------------------------------------------------------------ quarantine
    def _create_quarantine_transfer(self):
        self.ensure_one()
        if self.quarantine_picking_id:
            return self.quarantine_picking_id
        picking = self.picking_id
        if not picking or not self.move_id or self.damaged_qty <= 0:
            return self.env['stock.picking']
        quarantine = self.quarantine_location_id or self._get_quarantine_location(
            picking.id)
        warehouse = picking.picking_type_id.warehouse_id
        picking_type = warehouse.int_type_id or picking.picking_type_id
        transfer = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'partner_id': picking.partner_id.id,
            'origin': self.name,
            'location_id': self.move_id.location_dest_id.id,
            'location_dest_id': quarantine.id,
            'company_id': picking.company_id.id,
            'move_ids': [Command.create({
                'product_id': self.product_id.id,
                'product_uom_qty': self.damaged_qty,
                'uom_id': self.uom_id.id,
                'location_id': self.move_id.location_dest_id.id,
                'location_dest_id': quarantine.id,
                'company_id': picking.company_id.id,
            })],
        })
        transfer.action_confirm()
        transfer.action_assign()
        self.quarantine_location_id = quarantine.id
        self.quarantine_picking_id = transfer.id
        return transfer

    def action_quarantine(self):
        for issue in self:
            if issue.state not in ('submitted', 'return_pending'):
                raise UserError(_('Submit the issue before moving goods to quarantine.'))
            issue._create_quarantine_transfer()
            issue.state = 'return_pending'
        return True

    # --------------------------------------------------------------- return
    def action_create_return(self):
        for issue in self:
            if issue.return_picking_id:
                raise UserError(_('A supplier return already exists for %s.', issue.name))
            if issue.state not in ('submitted', 'return_pending'):
                raise UserError(_('Submit the issue before creating a return.'))
            if issue.picking_id.state != 'done':
                raise UserError(_('Validate the goods receipt before returning goods.'))
            if not issue.damaged_qty:
                raise UserError(_('There is no damaged quantity to return.'))
            quarantine_pick = issue._create_quarantine_transfer()
            source_location = (issue.quarantine_location_id
                               or issue.picking_id.location_dest_id)
            return_picking = issue.picking_id._create_return()
            keep_move = False
            for move in return_picking.move_ids:
                if move.product_id == issue.product_id and not keep_move:
                    keep_move = True
                    move.write({
                        'product_uom_qty': issue.damaged_qty,
                        'location_id': source_location.id,
                    })
                else:
                    move.unlink()
            return_picking.write({
                'origin': False,
                'location_id': source_location.id,
                'vuma_receipt_issue_id': issue.id,
                'vuma_pod_state': 'waived',
                'vuma_pod_waiver_reason': _('Supplier return, no customer delivery.'),
            })
            return_picking.move_ids.write({'location_id': source_location.id})
            return_picking.action_confirm()
            issue.write({
                'return_picking_id': return_picking.id,
                'quarantine_picking_id': quarantine_pick.id or
                issue.quarantine_picking_id.id,
                'state': 'return_pending',
            })
            issue.message_post(
                body=_('Supplier return %s created from %s.',
                       return_picking.name, issue.name))
        return True

    def action_create_resolution(self):
        for issue in self:
            if issue.state not in ('return_pending', 'submitted', 'returned'):
                raise UserError(_('Submit the issue before requesting a credit or refund.'))
            if issue.debit_note_id or issue.refund_request_id:
                raise UserError(_('A credit or refund request already exists.'))
            if issue.amount <= 0:
                raise UserError(_('Set a unit price on the issue so a claim can be valued.'))
            if issue.resolution_type == 'refund':
                request = self.env['vuma.supplier.refund.request'].create({
                    'issue_id': issue.id,
                    'supplier_id': issue.partner_id.id,
                    'purchase_id': issue.purchase_id.id or False,
                    'bill_id': issue.bill_id.id or False,
                    'company_id': issue.company_id.id,
                    'amount': issue.amount,
                    'reason': issue.reason,
                })
                request.action_submit()
                issue.refund_request_id = request.id
            else:
                move = self.env['account.move'].with_company(issue.company_id).create({
                    'move_type': 'in_refund',
                    'partner_id': issue.partner_id.id,
                    'invoice_date': fields.Date.context_today(issue),
                    'date': fields.Date.context_today(issue),
                    'ref': issue.name,
                    'invoice_origin': issue.purchase_id.name or issue.picking_id.name,
                    'company_id': issue.company_id.id,
                    'invoice_line_ids': [Command.create({
                        'product_id': issue.product_id.id,
                        'name': _('Damaged goods returned - %(product)s (%(issue)s)',
                                  product=issue.product_id.display_name,
                                  issue=issue.name),
                        'quantity': issue.damaged_qty,
                        'price_unit': issue.unit_price,
                        'tax_ids': [Command.clear()],
                    })],
                })
                issue._copy_photos_to(move, 'Damage evidence for %s' % issue.name)
                issue.debit_note_id = move.id
                issue.message_post(body=_('Debit note %s requested.', move.name or move.ref))
            if issue.return_picking_id and issue.return_picking_id.state != 'done':
                issue.state = 'returned'
            else:
                issue.state = 'returned' if issue.return_picking_id else issue.state
        return True

    def _copy_photos_to(self, target, description):
        self.ensure_one()
        for photo in self.photo_ids:
            self.env['ir.attachment'].create({
                'name': photo.name,
                'datas': base64.b64encode(photo.raw or b''),
                'mimetype': photo.mimetype,
                'res_model': target._name,
                'res_id': target.id,
                'description': description,
            })

    def action_complete_return(self):
        for issue in self:
            if not issue.return_picking_id:
                raise UserError(_('Create the supplier return first.'))
            if issue.return_picking_id.state != 'done':
                raise UserError(_('Validate the supplier return before completing it.'))
            if not (issue.debit_note_id or issue.refund_request_id):
                raise UserError(_('Create the credit or refund request first.'))
            issue.write({
                'state': 'completed',
                'completed_by_id': self.env.user.id,
                'completed_date': fields.Datetime.now(),
            })
            self.env['vuma.audit.log'].log(issue, 'approve', note='Return completed')
        return True

    def action_print_issue(self):
        self.ensure_one()
        return self.env.ref(
            'vuma_warehouse_ops.action_report_receipt_issue').report_action(self)

    def action_view_return(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'form',
            'res_id': self.return_picking_id.id,
        }

    def action_view_debit_note(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': self.debit_note_id.id,
        }


class VumaSupplierRefundRequest(models.Model):
    _name = 'vuma.supplier.refund.request'
    _description = 'Supplier Cash Refund Request'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'amount')

    name = fields.Char(
        string='Reference', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    date = fields.Date(default=fields.Date.context_today, required=True)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, required=True)
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True)
    supplier_id = fields.Many2one(
        'res.partner', string='Supplier', required=True, index=True,
        domain="[('supplier_rank', '>', 0)]")
    issue_id = fields.Many2one(
        'vuma.receipt.issue', string='Receiving Issue', required=True, index=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', index=True)
    bill_id = fields.Many2one('account.move', string='Supplier Invoice', index=True)
    amount = fields.Monetary(currency_field='currency_id', required=True)
    reason = fields.Char(string='Reason')
    notes = fields.Text(string='Notes')
    state = fields.Selection(
        [('draft', 'Draft'), ('submitted', 'Submitted'),
         ('approved', 'Approved'), ('refunded', 'Refunded'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    submitted_by_id = fields.Many2one('res.users', readonly=True, copy=False)
    submitted_date = fields.Datetime(readonly=True, copy=False)
    approved_by_id = fields.Many2one('res.users', readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.supplier.refund.request') or _('New')
        return super().create(vals_list)

    def action_submit(self):
        for request in self:
            if request.state != 'draft':
                raise UserError(_('Only a draft refund request can be submitted.'))
            request.write({
                'state': 'submitted',
                'submitted_by_id': self.env.user.id,
                'submitted_date': fields.Datetime.now(),
            })
        return True

    def action_approve(self):
        for request in self:
            if request.state != 'submitted':
                raise UserError(_('Only a submitted refund request can be approved.'))
            request.write({
                'state': 'approved',
                'approved_by_id': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
        return True

    def action_mark_refunded(self):
        for request in self:
            if request.state != 'approved':
                raise UserError(_('Approve the refund request first.'))
            request.state = 'refunded'
        return True


class StockPickingReceivingIssue(models.Model):
    _inherit = 'stock.picking'

    vuma_receipt_issue_ids = fields.One2many(
        'vuma.receipt.issue', 'picking_id', string='Receiving Issues')
    vuma_receipt_issue_count = fields.Integer(
        compute='_compute_receipt_issue_count')

    @api.depends('vuma_receipt_issue_ids')
    def _compute_receipt_issue_count(self):
        for picking in self:
            picking.vuma_receipt_issue_count = len(picking.vuma_receipt_issue_ids)

    def action_view_receipt_issues(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Receiving Issues'),
            'res_model': 'vuma.receipt.issue',
            'view_mode': 'list,form',
            'domain': [('picking_id', '=', self.id)],
            'context': {'default_picking_id': self.id},
        }


class PurchaseOrderReceivingIssue(models.Model):
    _inherit = 'purchase.order'

    vuma_receipt_issue_ids = fields.One2many(
        'vuma.receipt.issue', 'purchase_id', string='Receiving Issues')
    vuma_receipt_issue_count = fields.Integer(
        compute='_compute_receipt_issue_count')

    @api.depends('vuma_receipt_issue_ids')
    def _compute_receipt_issue_count(self):
        for order in self:
            order.vuma_receipt_issue_count = len(order.vuma_receipt_issue_ids)

    def action_view_receipt_issues(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Receiving Issues'),
            'res_model': 'vuma.receipt.issue',
            'view_mode': 'list,form',
            'domain': [('purchase_id', '=', self.id)],
            'context': {'default_purchase_id': self.id},
        }


class AccountMoveReceivingIssue(models.Model):
    _inherit = 'account.move'

    vuma_receipt_issue_ids = fields.One2many(
        'vuma.receipt.issue', 'bill_id', string='Receiving Issues')
    vuma_receipt_issue_count = fields.Integer(
        compute='_compute_receipt_issue_count')

    @api.depends('vuma_receipt_issue_ids')
    def _compute_receipt_issue_count(self):
        for move in self:
            move.vuma_receipt_issue_count = len(move.vuma_receipt_issue_ids)

    def action_view_receipt_issues(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Receiving Issues'),
            'res_model': 'vuma.receipt.issue',
            'view_mode': 'list,form',
            'domain': [('bill_id', '=', self.id)],
        }


class StockPickingReturnIssueLink(models.Model):
    _inherit = 'stock.picking'

    vuma_receipt_issue_id = fields.Many2one(
        'vuma.receipt.issue', string='Receiving Issue', readonly=True, copy=False)
