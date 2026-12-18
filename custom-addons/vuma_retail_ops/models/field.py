# -*- coding: utf-8 -*-
"""Idempotent field-app actions and offline synchronisation."""
import base64
import json
import logging

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class VumaFieldAction(models.Model):
    _name = 'vuma.field.action'
    _description = 'Field App Action'
    _order = 'create_date desc, id desc'

    client_uuid = fields.Char(
        string='Client UUID', required=True, index=True, copy=False)
    action_type = fields.Selection(
        [('pod', 'Proof of Delivery'), ('expense', 'Trip Expense'),
         ('return', 'Delivery Return'), ('collection', 'Customer Collection'),
         ('checkin', 'Trip Check-in'), ('credit', 'Credit Note'),
         ('location', 'Location Ping'), ('signature', 'Customer Signature'),
         ('delivery_start', 'Delivery Started')],
        string='Action', required=True, index=True)
    user_id = fields.Many2one(
        'res.users', string='User', default=lambda self: self.env.user,
        required=True, index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company,
        required=True)
    picking_id = fields.Many2one('stock.picking', string='Delivery')
    trip_id = fields.Many2one('vuma.delivery.trip', string='Trip')
    partner_id = fields.Many2one(
        'res.partner', string='Customer',
        domain="[('customer_rank', '>', 0)]")
    payload = fields.Text(string='Payload')
    state = fields.Selection(
        [('received', 'Received'), ('processed', 'Processed'),
         ('failed', 'Failed'), ('duplicate', 'Duplicate')],
        string='Status', default='received', required=True, index=True)
    result = fields.Text(string='Result')
    error = fields.Text(string='Error')
    processed_date = fields.Datetime(string='Processed On', readonly=True)

    _sql_constraints = [
        ('client_uuid_uniq', 'unique(client_uuid)',
         'This offline action has already been received.'),
    ]

    @api.model
    def receive(self, action_type, client_uuid, payload):
        """Create or return the existing action for a client UUID."""
        existing = self.search([('client_uuid', '=', client_uuid)], limit=1)
        if existing:
            existing.state = 'duplicate'
            return existing
        payload = payload or {}
        picking_id = payload.get('picking_id') or False
        trip_id = payload.get('trip_id') or False
        partner_id = payload.get('partner_id') or False
        return self.create({
            'client_uuid': client_uuid,
            'action_type': action_type,
            'user_id': self.env.user.id,
            'company_id': self.env.company.id,
            'picking_id': picking_id,
            'trip_id': trip_id,
            'partner_id': partner_id,
            'payload': json.dumps(payload, default=str),
        })

    def process(self):
        for action in self:
            if action.state in ('processed', 'duplicate'):
                continue
            try:
                payload = json.loads(action.payload or '{}')
                method = getattr(
                    action, '_process_%s' % action.action_type, None)
                if not method:
                    raise UserError(_('Unknown field action type.'))
                result = method(payload) or {}
                action.write({
                    'state': 'processed',
                    'result': json.dumps(result, default=str),
                    'processed_date': fields.Datetime.now(),
                    'error': False,
                })
            except Exception as exc:  # keep the action for retry / support
                _logger.exception('Field action %s failed', action.client_uuid)
                action.write({
                    'state': 'failed',
                    'error': str(exc),
                    'processed_date': fields.Datetime.now(),
                })
        return True

    def _check_own_trip(self, trip):
        user = self.env.user
        if trip.driver_id != user and not (
                user.has_group('vuma_retail_ops.group_vuma_ops_manager')
                or user.has_group('vuma_retail_ops.group_vuma_owner')
                or user.has_group('base.group_system')):
            raise AccessError(_('This trip is not assigned to you.'))

    def _check_own_picking(self, picking):
        user = self.env.user
        if picking.vuma_trip_id:
            self._check_own_trip(picking.vuma_trip_id)
        elif picking.user_id and picking.user_id != user and not (
                user.has_group('vuma_retail_ops.group_vuma_ops_manager')
                or user.has_group('base.group_system')):
            raise AccessError(_('This delivery is not assigned to you.'))

    def _process_pod(self, payload):
        picking = self.env['stock.picking'].browse(
            int(payload.get('picking_id') or self.picking_id.id or 0))
        if not picking.exists():
            raise UserError(_('The delivery no longer exists.'))
        self._check_own_picking(picking)
        signature = payload.get('signature') or ''
        if signature.startswith('data:'):
            signature = signature.split(',', 1)[-1]
        photo = payload.get('photo') or ''
        if photo.startswith('data:'):
            photo = photo.split(',', 1)[-1]
        picking.action_vuma_capture_pod({
            'name': payload.get('name'),
            'signature': signature,
            'photo': photo or False,
            'id_number': payload.get('id_number') or '',
            'damage': bool(payload.get('damage')),
            'latitude': payload.get('latitude') or 0.0,
            'longitude': payload.get('longitude') or 0.0,
            'notes': payload.get('notes') or '',
            'result': payload.get('result') or 'full',
        })
        return {'picking': picking.name, 'pod_state': picking.vuma_pod_state}

    def _process_expense(self, payload):
        trip_id = int(payload.get('trip_id') or self.trip_id.id or 0)
        if trip_id:
            trip = self.env['vuma.delivery.trip'].browse(trip_id)
            if not trip.exists():
                raise UserError(_('The trip no longer exists.'))
            self._check_own_trip(trip)
        else:
            # Field reps can capture an expense without being assigned a trip.
            # Keep it on a single personal field-expense trip for the day so
            # the cash office still sees every slip and can verify it.
            today = fields.Date.context_today(self)
            trip = self.env['vuma.delivery.trip'].search([
                ('driver_id', '=', self.env.user.id),
                ('date', '=', today),
                ('town', '=', 'Field Expenses'),
            ], limit=1)
            if not trip:
                trip = self.env['vuma.delivery.trip'].create({
                    'driver_id': self.env.user.id,
                    'date': today,
                    'town': 'Field Expenses',
                    'company_id': self.env.company.id,
                    'state': 'draft',
                })
        receipt = payload.get('receipt') or ''
        if receipt.startswith('data:'):
            receipt = receipt.split(',', 1)[-1]
        expense = self.env['vuma.trip.expense'].create({
            'trip_id': trip.id,
            'date': payload.get('date') or fields.Date.context_today(self),
            'category': payload.get('category') or 'fuel',
            'description': payload.get('description') or _('Field expense'),
            'amount': float(payload.get('amount') or 0.0),
            'receipt': receipt or False,
            'notes': payload.get('notes') or '',
            'state': 'submitted',
        })
        return {'expense': expense.id, 'trip': trip.name}

    def _process_return(self, payload):
        trip = self.env['vuma.delivery.trip'].browse(
            int(payload.get('trip_id') or self.trip_id.id or 0))
        picking = self.env['stock.picking'].browse(
            int(payload.get('picking_id') or self.picking_id.id or 0))
        if not picking.exists():
            raise UserError(_('The delivery no longer exists.'))
        self._check_own_picking(picking)
        photo = payload.get('photo') or ''
        if photo.startswith('data:'):
            photo = photo.split(',', 1)[-1]
        return_rec = self.env['vuma.delivery.return'].create({
            'trip_id': trip.id or False,
            'picking_id': picking.id,
            'invoice_id': picking.sale_id.invoice_ids[:1].id or False,
            'partner_id': picking.partner_id.id,
            'company_id': picking.company_id.id,
            'product_id': int(payload.get('product_id')),
            'quantity': float(payload.get('quantity') or 0.0),
            'uom_id': int(payload.get('uom_id')) if payload.get('uom_id') else False,
            'price_unit': float(payload.get('price_unit') or 0.0),
            'reason': payload.get('reason') or 'other',
            'action': payload.get('action') or 'quarantine',
            'photo': photo or False,
            'notes': payload.get('notes') or '',
        })
        return_rec.action_submit()
        return {'return': return_rec.name, 'state': return_rec.state}

    def _process_collection(self, payload):
        partner = self.env['res.partner'].browse(
            int(payload.get('partner_id') or self.partner_id.id or 0))
        if not partner.exists():
            raise UserError(_('The customer no longer exists.'))
        journal = self.env['account.journal'].search([
            ('type', 'in', ('cash', 'bank')),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        if not journal:
            raise UserError(_('No cash or bank journal is configured.'))
        invoice_ids = payload.get('invoice_ids') or []
        if isinstance(invoice_ids, str):
            invoice_ids = [part for part in invoice_ids.split(',') if part.strip()]
        elif not isinstance(invoice_ids, (list, tuple)):
            invoice_ids = [invoice_ids]
        invoice_ids = [int(i) for i in invoice_ids if str(i).strip().isdigit()]
        post = str(payload.get('post') or '').lower() in ('1', 'true', 'yes')
        method_line = False
        if post:
            # Validate first: posting must not leave a half-made receipt behind
            # when the journal is not configured for electronic payments.
            available = journal._get_available_payment_method_lines('inbound')
            if not available:
                raise UserError(_(
                    'The journal %s has no inbound payment method. '
                    'Configure one in Odoo before recording payments.'
                ) % journal.display_name)
            method_line = available[:1].id
        amount = float(payload.get('amount') or 0.0)
        if post and amount <= 0:
            raise UserError(_('The amount must be positive.'))
        photo = payload.get('photo') or ''
        if photo.startswith('data:'):
            photo = photo.split(',', 1)[-1]
        receipt = self.env['vuma.cash.receipt'].sudo().create({
            'receipt_type': 'customer',
            'partner_id': partner.id,
            'employee_id': self.env.user.id,
            'amount': amount,
            'journal_id': journal.id,
            'invoice_ids': [(6, 0, invoice_ids)],
            'received_by_id': self.env.user.id,
            'payer_name': (payload.get('payer_name') or '').strip()
            or partner.name,
            'payment_photo': photo or False,
            'reference': payload.get('reference') or _('Field collection'),
            'notes': payload.get('notes') or '',
            'payment_method_line_id': method_line,
        })
        if post:
            try:
                receipt.sudo().action_post()
            except Exception:
                # Only discard the receipt while it still holds no money. If
                # posting got as far as creating a payment, this receipt is
                # the only thing that explains where that money came from --
                # unlinking it would strand the payment with no trace of its
                # source and no way to reconcile it.
                if not receipt.payment_ids and not receipt.move_id:
                    receipt.sudo().unlink()
                raise
        return {'receipt': receipt.name, 'receipt_id': receipt.id,
                'state': receipt.state,
                'payment_id': receipt.payment_id.id or False,
                'payment_ids': receipt.payment_ids.ids,
                'allocated_amount': receipt.allocated_amount,
                'unallocated_amount': receipt.unallocated_amount}

    def _process_location(self, payload):
        vals = dict(payload)
        if self.trip_id and not vals.get('trip_id'):
            vals['trip_id'] = self.trip_id.id
        if self.picking_id and not vals.get('picking_id'):
            vals['picking_id'] = self.picking_id.id
        ping = self.env['vuma.staff.location']._vuma_record_ping(
            user=self.env.user, vals=dict(vals, source='field'))
        return {
            'location_id': ping.id,
            'latitude': ping.latitude,
            'longitude': ping.longitude,
            'recorded_at': str(ping.recorded_at),
        }

    def _process_delivery_start(self, payload):
        picking = self.env['stock.picking'].browse(
            int(payload.get('picking_id') or self.picking_id.id or 0))
        if not picking.exists():
            raise UserError(_('The delivery no longer exists.'))
        self._check_own_picking(picking)
        picking.action_vuma_start_delivery()
        return {
            'picking': picking.name,
            'vuma_delivery_started': str(picking.vuma_delivery_started),
        }

    def _process_signature(self, payload):
        """Customer signature on the tablet; save on POD and email customer."""
        picking = self.env['stock.picking'].browse(
            int(payload.get('picking_id') or self.picking_id.id or 0))
        if not picking.exists():
            raise UserError(_('The delivery no longer exists.'))
        self._check_own_picking(picking)
        signature = payload.get('signature') or ''
        if signature.startswith('data:'):
            signature = signature.split(',', 1)[-1]
        name = (payload.get('name') or picking.vuma_pod_name
                or picking.partner_id.name or '').strip()
        if not name:
            raise UserError(_('The name of the person signing is required.'))
        if not signature:
            raise UserError(_('The customer signature is required.'))
        picking.action_vuma_capture_pod({
            'name': name,
            'signature': signature,
            'photo': payload.get('photo') or False,
            'id_number': payload.get('id_number') or '',
            'damage': bool(payload.get('damage')),
            'latitude': payload.get('latitude') or 0.0,
            'longitude': payload.get('longitude') or 0.0,
            'notes': payload.get('notes') or '',
            'result': payload.get('result') or 'full',
        })
        emailed = False
        email_error = ''
        if picking.partner_id.email:
            try:
                picking.action_vuma_email_pod()
                emailed = True
            except Exception as exc:  # keep signature even if mail fails
                email_error = str(exc)
        # A signature may also belong to a customer invoice without a
        # delivery. Attach it to the partner comment/documents when asked.
        invoice = self.env['account.move'].sudo().browse(
            int(payload.get('invoice_id') or 0))
        if invoice.exists() and invoice.move_type == 'out_invoice':
            invoice.message_post(body=_(
                'Customer signature captured by %s.', self.env.user.name))
        return {
            'picking': picking.name,
            'pod_state': picking.vuma_pod_state,
            'signed_by': name,
            'signed_on': str(picking.vuma_pod_signed_on),
            'emailed': emailed,
            'email_to': picking.partner_id.email or '',
            'email_error': email_error,
        }

    def _process_checkin(self, payload):
        trip = self.env['vuma.delivery.trip'].browse(
            int(payload.get('trip_id') or self.trip_id.id or 0))
        result = {}
        if trip.exists():
            self._check_own_trip(trip)
            trip.message_post(body=payload.get('notes') or _('Driver check-in'))
            result = {'trip': trip.name}
            if not trip.departure_datetime and trip.state in (
                    'loading', 'dispatched'):
                trip.departure_datetime = fields.Datetime.now()
        if payload.get('latitude') is not None \
                and payload.get('longitude') is not None:
            result['location'] = self._process_location(payload)
        return result

    def _process_credit(self, payload):
        """Issue a credit note against a posted customer invoice."""
        invoice = self.env['account.move'].sudo().browse(
            int(payload.get('invoice_id') or 0))
        if not invoice.exists() or invoice.move_type != 'out_invoice':
            raise UserError(_('The invoice no longer exists.'))
        if invoice.state != 'posted':
            raise UserError(_('Only posted invoices can be credited.'))
        reason = (payload.get('reason') or '').strip()
        if not reason:
            raise UserError(_('A reason is required for a credit note.'))
        amount = float(payload.get('amount') or 0.0)
        refund = self._create_credit_note(invoice, amount, reason)
        return {
            'credit_note': refund.name,
            'credit_note_id': refund.id,
            'invoice_id': invoice.id,
            'invoice_name': invoice.name,
            'amount': refund.amount_total,
            'state': refund.state,
        }

    def _create_credit_note(self, invoice, amount, reason):
        """Reverse ``invoice`` in full, or credit ``amount`` (the VAT-inclusive
        amount the customer sees) partially.

        A full reversal goes through the standard wizard so taxes, fiscal
        positions and the audit link all behave exactly like the web app.  A
        partial credit note is a single line that reuses the invoice's income
        account and taxes so VAT still lands in the right place.
        """
        today = fields.Date.context_today(self)
        partial = amount > 0 and amount < invoice.amount_total
        if not partial:
            wizard = self.env['account.move.reversal'].sudo().create({
                'move_ids': [Command.set(invoice.ids)],
                'date': today,
                'reason': reason,
                'journal_id': invoice.journal_id.id,
                'company_id': invoice.company_id.id,
            })
            wizard.reverse_moves()
            refund = wizard.new_move_ids[:1]
            if not refund:
                raise UserError(_('The credit note could not be created.'))
            if refund.state != 'posted':
                try:
                    self._mirror_invoice_lines(invoice, refund)
                    refund.sudo().action_post()
                except Exception:
                    # Leave nothing the next attempt would duplicate.
                    refund.sudo().unlink()
                    raise
            return refund

        source = invoice.invoice_line_ids.filtered(
            lambda line: line.display_type == 'product')[:1]
        if not source or not source.account_id:
            raise UserError(_(
                'This invoice has no product line that can be credited.'))
        price_unit = self._price_unit_for_total(
            source.tax_ids, invoice.currency_id, amount,
            source.product_id, invoice.partner_id)
        refund = self.env['account.move'].sudo().create({
            'move_type': 'out_refund',
            'partner_id': invoice.partner_id.id,
            'company_id': invoice.company_id.id,
            'journal_id': invoice.journal_id.id,
            'invoice_date': today,
            'date': today,
            'invoice_origin': invoice.name,
            'ref': reason,
            'narration': reason,
            'line_ids': [Command.create({
                'name': reason,
                'display_type': 'product',
                'account_id': source.account_id.id,
                'quantity': 1.0,
                'price_unit': price_unit,
                'tax_ids': [Command.set(source.tax_ids.ids)],
            })],
        })
        try:
            refund.action_post()
        except Exception:
            refund.sudo().unlink()
            raise
        return refund

    @api.model
    def _price_unit_for_total(self, taxes, currency, amount, product, partner):
        """The price unit whose tax-inclusive total is ``amount``.

        Works whether the taxes are configured to be added on top of the
        price or already included in it, so the field app can always ask for
        the amount the customer reads on the invoice.
        """
        price_unit = amount
        for _ in range(3):
            total = taxes.compute_all(
                price_unit, currency, 1.0, product, partner,
            )['total_included']
            if not total or abs(total - amount) < 0.005:
                break
            price_unit = price_unit * amount / total
        return price_unit

    def _mirror_invoice_lines(self, invoice, refund):
        """Make the credit note carry exactly what the customer was invoiced.

        Invoices priced while the tax master data said "prices exclude VAT"
        are reversed against today's "prices include VAT" setting, so a plain
        reversal credits less than the invoice charged (a R368 invoice would
        only be credited R320).  Scaling the copied price units back onto the
        original subtotals keeps the credit note equal to the invoice whatever
        the tax configuration says at the time.
        """
        sources = invoice.line_ids.filtered(
            lambda line: line.display_type == 'product')
        targets = refund.line_ids.filtered(
            lambda line: line.display_type == 'product')
        for source, target in zip(sources, targets):
            if not source.price_subtotal or not target.price_subtotal:
                continue
            if abs(target.price_subtotal - source.price_subtotal) < 0.005:
                continue
            target.price_unit = (
                source.price_unit * source.price_subtotal
                / target.price_subtotal
            )

    def _process_checkin(self, payload):
        trip = self.env['vuma.delivery.trip'].browse(
            int(payload.get('trip_id') or self.trip_id.id or 0))
        if trip.exists():
            self._check_own_trip(trip)
            trip.message_post(body=_(
                'Driver checked in at %(lat)s, %(lon)s. %(notes)s',
                lat=payload.get('latitude'), lon=payload.get('longitude'),
                notes=payload.get('notes') or ''))
            return {'trip': trip.name}
        return {'ok': True}
