# -*- coding: utf-8 -*-
"""Customer visit and supplier calendar bookings with attendance tracking."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class CalendarEventAppointment(models.Model):
    _inherit = 'calendar.event'

    vuma_appointment_type = fields.Selection(
        [('customer_visit', 'Customer Visit'), ('supplier_booking', 'Supplier Booking'),
         ('other', 'Other Appointment')],
        string='Appointment Type', index=True, tracking=True)
    vuma_visit_state = fields.Selection(
        [('planned', 'Planned'), ('checked_in', 'On Site'), ('completed', 'Completed'),
         ('missed', 'No-show / Missed'), ('cancelled', 'Cancelled')],
        string='Visit Status', default='planned', tracking=True, index=True)
    vuma_customer_id = fields.Many2one(
        'res.partner', string='Customer', index=True, tracking=True,
        domain="[('customer_rank','>',0)]")
    vuma_rep_id = fields.Many2one(
        'res.users', string='Representative', tracking=True,
        default=lambda self: self.env.user)
    vuma_supplier_id = fields.Many2one(
        'res.partner', string='Supplier', domain="[('supplier_rank','>',0)]")
    vuma_purpose = fields.Char(string='Purpose of Visit')
    vuma_checkin_at = fields.Datetime(string='Checked In', readonly=True, copy=False)
    vuma_checkin_latitude = fields.Float(string='Check-in Latitude', digits=(10, 7), readonly=True)
    vuma_checkin_longitude = fields.Float(string='Check-in Longitude', digits=(10, 7), readonly=True)
    vuma_checkout_at = fields.Datetime(string='Checked Out', readonly=True, copy=False)
    vuma_actual_duration = fields.Float(
        string='Time On Site (hours)', compute='_compute_vuma_actual_duration', store=True)
    vuma_outcome = fields.Text(string='Visit Outcome / Notes')
    vuma_company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)

    @api.depends('vuma_checkin_at', 'vuma_checkout_at')
    def _compute_vuma_actual_duration(self):
        for event in self:
            if event.vuma_checkin_at and event.vuma_checkout_at:
                delta = event.vuma_checkout_at - event.vuma_checkin_at
                event.vuma_actual_duration = max(delta.total_seconds() / 3600.0, 0.0)
            else:
                event.vuma_actual_duration = 0.0

    @api.constrains('vuma_appointment_type', 'start', 'stop', 'vuma_rep_id',
                    'vuma_supplier_id', 'vuma_visit_state')
    def _check_vuma_booking_overlap(self):
        for event in self:
            if not event.vuma_appointment_type or event.vuma_visit_state in ('cancelled', 'missed'):
                continue
            if not event.start or not event.stop:
                continue
            domain = [
                ('id', '!=', event.id),
                ('vuma_appointment_type', '!=', False),
                ('vuma_visit_state', 'not in', ('cancelled', 'missed')),
                ('start', '<', event.stop),
                ('stop', '>', event.start),
            ]
            if event.vuma_appointment_type == 'supplier_booking' and event.vuma_supplier_id:
                domain.append(('vuma_supplier_id', '=', event.vuma_supplier_id.id))
            elif event.vuma_rep_id:
                domain.append(('vuma_rep_id', '=', event.vuma_rep_id.id))
            else:
                continue
            clash = self.sudo().search_count(domain)
            if clash:
                raise ValidationError(_(
                    'This time overlaps another appointment for the same '
                    'representative or supplier. Choose another slot.'))

    def action_vuma_checkin(self, latitude=None, longitude=None):
        for event in self:
            if event.vuma_visit_state != 'planned':
                raise UserError(_('Only a planned appointment can be checked in.'))
            event.write({
                'vuma_checkin_at': fields.Datetime.now(),
                'vuma_checkin_latitude': latitude or 0.0,
                'vuma_checkin_longitude': longitude or 0.0,
                'vuma_visit_state': 'checked_in',
            })
        return True

    def action_vuma_checkout(self, outcome=None):
        for event in self:
            if event.vuma_visit_state != 'checked_in':
                raise UserError(_('Check in before checking out.'))
            event.write({
                'vuma_checkout_at': fields.Datetime.now(),
                'vuma_visit_state': 'completed',
                'vuma_outcome': outcome or event.vuma_outcome,
            })
            partner = event.vuma_customer_id or event.vuma_supplier_id
            if partner:
                partner.message_post(body=_(
                    'Appointment "%(name)s" completed by %(rep)s. Time on site: '
                    '%(hours).2f hours.', name=event.name,
                    rep=event.vuma_rep_id.name or '-',
                    hours=event.vuma_actual_duration))
        return True

    def action_vuma_mark_missed(self):
        for event in self:
            if event.vuma_visit_state in ('completed', 'cancelled'):
                raise UserError(_('This appointment is already closed.'))
            event.vuma_visit_state = 'missed'
        return True

    @api.model
    def vuma_create_booking(self, appointment_type, partner_id, rep_id, start, stop,
                            purpose=None, supplier_id=None, notes=None):
        """Create a booking from the field app, back office or supplier portal.

        Raises on a clash; the calendar event is the single source of truth for
        both customer visits and supplier bookings.
        """
        partner = self.env['res.partner'].browse(partner_id)
        if appointment_type not in ('customer_visit', 'supplier_booking', 'other'):
            raise ValidationError(_('Unknown appointment type.'))
        if not start or not stop or stop <= start:
            raise ValidationError(_('The appointment end time must be after the start time.'))
        if appointment_type == 'supplier_booking' and not (supplier_id or partner.supplier_rank):
            raise ValidationError(_('Select the supplier for this booking.'))
        return self.create({
            'name': purpose or _('%(type)s — %(partner)s', type=dict(
                self._fields['vuma_appointment_type'].selection).get(appointment_type),
                partner=partner.name),
            'vuma_appointment_type': appointment_type,
            'vuma_customer_id': partner.id if appointment_type != 'supplier_booking' else False,
            'vuma_supplier_id': supplier_id or (partner.id if partner.supplier_rank else False),
            'vuma_rep_id': rep_id or self.env.user.id,
            'start': start,
            'stop': stop,
            'allday': False,
            'description': notes,
            'vuma_purpose': purpose,
            'vuma_visit_state': 'planned',
            'user_id': rep_id or self.env.user.id,
            'partner_ids': [(6, 0, [rep_id or self.env.user.id])],
        })

    @api.model
    def _cron_mark_missed_appointments(self):
        cutoff = fields.Datetime.subtract(fields.Datetime.now(), hours=2)
        stale = self.sudo().search([
            ('vuma_appointment_type', '!=', False),
            ('vuma_visit_state', '=', 'planned'),
            ('stop', '<', cutoff),
        ])
        stale.write({'vuma_visit_state': 'missed'})
        return len(stale)
