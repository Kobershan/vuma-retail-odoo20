# -*- coding: utf-8 -*-
"""Delivery start timestamps and live driver / representative locations."""
import math
from datetime import datetime, timezone

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class StockPickingDeliveryTracking(models.Model):
    _inherit = 'stock.picking'

    vuma_delivery_started = fields.Datetime(
        string='Delivery Started', copy=False, tracking=True, index=True,
        help='When the driver left for this delivery. Used together with the '
             'completion date to calculate the delivery duration.')
    vuma_delivery_duration_minutes = fields.Float(
        string='Delivery Duration (minutes)',
        compute='_compute_vuma_delivery_duration')
    vuma_delivery_duration_hours = fields.Float(
        string='Delivery Duration (hours)',
        compute='_compute_vuma_delivery_duration')

    @api.depends('vuma_delivery_started', 'date_done', 'state',
                 'vuma_trip_id.departure_datetime')
    def _compute_vuma_delivery_duration(self):
        now = fields.Datetime.now()
        for picking in self:
            start = picking.vuma_delivery_started or (
                picking.vuma_trip_id.departure_datetime
                if picking.vuma_trip_id else False)
            if not start:
                picking.vuma_delivery_duration_minutes = 0.0
                picking.vuma_delivery_duration_hours = 0.0
                continue
            end = picking.date_done if picking.state == 'done' \
                and picking.date_done else now
            minutes = max(0.0, (end - start).total_seconds() / 60.0)
            picking.vuma_delivery_duration_minutes = round(minutes, 2)
            picking.vuma_delivery_duration_hours = round(minutes / 60.0, 4)

    def action_vuma_start_delivery(self):
        """Mark the delivery (and its trip) as started now."""
        now = fields.Datetime.now()
        for picking in self:
            if picking.state in ('cancel',):
                raise UserError('A cancelled delivery cannot be started.')
            if not picking.vuma_delivery_started:
                picking.vuma_delivery_started = now
            trip = picking.vuma_trip_id
            if trip and not trip.departure_datetime:
                trip.departure_datetime = now
            picking.message_post(body='Delivery started.')
        return True

    def action_start_delivery(self):
        return self.action_vuma_start_delivery()

    def button_validate(self):
        # Any normal validation of an outgoing delivery is at least as late
        # as its true start; fill a missing timestamp so duration is never
        # left blank for deliveries completed directly from the backend.
        for picking in self:
            if picking.picking_type_code == 'outgoing' \
                    and picking.state not in ('done', 'cancel') \
                    and not picking.vuma_delivery_started:
                picking.vuma_delivery_started = fields.Datetime.now()
        return super().button_validate()


class VumaStaffLocation(models.Model):
    _name = 'vuma.staff.location'
    _description = 'Staff Location Ping'
    _order = 'recorded_at desc, id desc'
    _rec_name = 'display_name'

    user_id = fields.Many2one(
        'res.users', string='Driver / Rep', required=True, index=True,
        default=lambda self: self.env.user, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', index=True,
        default=lambda self: self.env.company, required=True)
    trip_id = fields.Many2one(
        'vuma.delivery.trip', string='Delivery Trip', index=True,
        ondelete='set null')
    picking_id = fields.Many2one(
        'stock.picking', string='Delivery', index=True, ondelete='set null')
    latitude = fields.Float(
        string='Latitude', digits=(10, 7), required=True)
    longitude = fields.Float(
        string='Longitude', digits=(10, 7), required=True)
    accuracy = fields.Float(string='Accuracy (m)', digits=(10, 2))
    altitude = fields.Float(string='Altitude (m)', digits=(10, 2))
    speed = fields.Float(string='Speed (m/s)', digits=(10, 2))
    heading = fields.Float(string='Heading (degrees)', digits=(6, 2))
    recorded_at = fields.Datetime(
        string='Recorded At', required=True, index=True,
        default=lambda self: fields.Datetime.now())
    received_at = fields.Datetime(
        string='Received At', default=lambda self: fields.Datetime.now(),
        readonly=True)
    source = fields.Selection(
        [('android', 'Android App'), ('web', 'Web'), ('api', 'API'),
         ('field', 'Field Sync')],
        string='Source', default='android', required=True)
    client_uuid = fields.Char(string='Client UUID', index=True, copy=False)
    notes = fields.Char(string='Notes')
    display_name = fields.Char(
        string='Location', compute='_compute_display_name')

    @api.depends('user_id.name', 'latitude', 'longitude', 'recorded_at')
    def _compute_display_name(self):
        for ping in self:
            ping.display_name = '%s @ %.5f, %.5f' % (
                ping.user_id.name or '', ping.latitude or 0.0,
                ping.longitude or 0.0)

    @api.constrains('latitude', 'longitude')
    def _check_vuma_location_bounds(self):
        for ping in self:
            if not math.isfinite(ping.latitude) \
                    or not math.isfinite(ping.longitude) \
                    or not (-90.0 <= ping.latitude <= 90.0) \
                    or not (-180.0 <= ping.longitude <= 180.0) \
                    or (abs(ping.latitude) < 1e-9 and abs(ping.longitude) < 1e-9):
                raise ValidationError(
                    'Enter a valid GPS latitude (-90..90) and longitude '
                    '(-180..180); 0,0 is not accepted.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('received_at'):
                vals['received_at'] = fields.Datetime.now()
        pings = super().create(vals_list)
        pings._vuma_update_latest_locations()
        return pings

    def _vuma_update_latest_locations(self):
        for ping in self:
            when = ping.recorded_at or ping.received_at or fields.Datetime.now()
            user = ping.user_id
            if not user.vuma_last_location_at \
                    or when >= user.vuma_last_location_at:
                user.sudo().write({
                    'vuma_last_location_id': ping.id,
                    'vuma_last_latitude': ping.latitude,
                    'vuma_last_longitude': ping.longitude,
                    'vuma_last_location_accuracy': ping.accuracy,
                    'vuma_last_location_at': when,
                })
            if ping.trip_id:
                trip = ping.trip_id.sudo()
                if not trip.vuma_last_location_at \
                        or when >= trip.vuma_last_location_at:
                    trip.write({
                        'vuma_last_location_user_id': ping.user_id.id,
                        'vuma_last_latitude': ping.latitude,
                        'vuma_last_longitude': ping.longitude,
                        'vuma_last_location_at': when,
                    })
        return True

    @api.model
    def _vuma_parse_recorded_at(self, value):
        if not value:
            return fields.Datetime.now()
        if isinstance(value, (int, float)):
            numeric = float(value)
            if numeric > 1e12:
                numeric /= 1000.0
            return datetime.fromtimestamp(numeric, tz=timezone.utc) \
                .replace(tzinfo=None)
        if isinstance(value, str):
            text = value.strip()
            if text.isdigit():
                return self._vuma_parse_recorded_at(int(text))
            try:
                text = text.replace('Z', '+00:00').replace(' ', 'T', 1)
                parsed = datetime.fromisoformat(text)
                if parsed.tzinfo:
                    parsed = parsed.astimezone(timezone.utc) \
                        .replace(tzinfo=None)
                return parsed
            except ValueError:
                pass
        return fields.Datetime.now()

    @api.model
    def _vuma_record_ping(self, user=None, vals=None):
        """Create a ping from an app/API payload, deduplicating by UUID."""
        vals = dict(vals or {})
        user = user or self.env.user
        latitude = vals.get('latitude', vals.get('lat'))
        longitude = vals.get('longitude', vals.get('lng', vals.get('lon')))
        if latitude is None or longitude is None:
            raise UserError('Latitude and longitude are required.')
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            raise UserError('Latitude and longitude must be numbers.')
        client_uuid = (vals.get('client_uuid') or '').strip()
        if client_uuid:
            existing = self.sudo().search(
                [('client_uuid', '=', client_uuid)], limit=1)
            if existing:
                return existing
        trip = self.env['vuma.delivery.trip'].sudo().browse(
            int(vals.get('trip_id') or 0))
        if vals.get('trip_id') and not trip.exists():
            raise UserError('The selected delivery trip no longer exists.')
        if not trip and vals.get('picking_id'):
            picking = self.env['stock.picking'].sudo().browse(
                int(vals['picking_id']))
            if picking.exists():
                trip = picking.vuma_trip_id
        if trip and user.id != trip.driver_id.id and not (
                user.has_group('vuma_retail_ops.group_vuma_ops_manager')
                or user.has_group('vuma_retail_ops.group_vuma_owner')
                or user.has_group('base.group_system')):
            raise AccessError(
                'You may only post locations for trips assigned to you.')
        recorded_at = self._vuma_parse_recorded_at(
            vals.get('recorded_at') or vals.get('timestamp'))
        ping = self.sudo().create({
            'user_id': user.id,
            'company_id': (trip.company_id.id if trip
                           else (vals.get('company_id')
                                 or user.company_id.id or self.env.company.id)),
            'trip_id': trip.id or False,
            'picking_id': vals.get('picking_id') or False,
            'latitude': latitude,
            'longitude': longitude,
            'accuracy': float(vals.get('accuracy') or 0.0),
            'altitude': float(vals.get('altitude') or 0.0),
            'speed': float(vals.get('speed') or 0.0),
            'heading': float(vals.get('heading') or 0.0),
            'recorded_at': recorded_at,
            'source': vals.get('source') or 'android',
            'client_uuid': client_uuid or False,
            'notes': vals.get('notes') or False,
        })
        if trip:
            ping.trip_id.sudo().message_post(
                body='Location updated: %.5f, %.5f (%s)' % (
                    ping.latitude, ping.longitude, ping.user_id.name or ''))
        return ping

    def action_vuma_open_map(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': 'https://www.openstreetmap.org/?mlat=%s&mlon=%s#map=16/%s/%s'
                   % (self.latitude, self.longitude, self.latitude,
                      self.longitude),
            'target': 'new',
        }


class ResUsersLocation(models.Model):
    _inherit = 'res.users'

    vuma_last_latitude = fields.Float(
        string='Last Latitude', digits=(10, 7), readonly=True)
    vuma_last_longitude = fields.Float(
        string='Last Longitude', digits=(10, 7), readonly=True)
    vuma_last_location_accuracy = fields.Float(
        string='Last Accuracy (m)', digits=(10, 2), readonly=True)
    vuma_last_location_at = fields.Datetime(
        string='Last Located At', readonly=True)
    vuma_last_location_id = fields.Many2one(
        'vuma.staff.location', string='Last Location', readonly=True,
        ondelete='set null', copy=False)
    vuma_location_ping_ids = fields.One2many(
        'vuma.staff.location', 'user_id', string='Location Pings')

    def action_vuma_record_location(self, vals=None):
        self.ensure_one()
        return self.env['vuma.staff.location']._vuma_record_ping(
            user=self, vals=vals)


class VumaDeliveryTripTracking(models.Model):
    _inherit = 'vuma.delivery.trip'

    vuma_last_latitude = fields.Float(
        string='Last Latitude', digits=(10, 7), readonly=True)
    vuma_last_longitude = fields.Float(
        string='Last Longitude', digits=(10, 7), readonly=True)
    vuma_last_location_at = fields.Datetime(
        string='Last Located At', readonly=True)
    vuma_last_location_user_id = fields.Many2one(
        'res.users', string='Last Located Driver', readonly=True,
        ondelete='set null')
    vuma_location_ping_ids = fields.One2many(
        'vuma.staff.location', 'trip_id', string='Location Pings')
    duration_minutes = fields.Float(
        string='Trip Duration (minutes)', compute='_compute_trip_duration')
    duration_hours = fields.Float(
        string='Trip Duration (hours)', compute='_compute_trip_duration')

    @api.depends('departure_datetime', 'return_datetime', 'state')
    def _compute_trip_duration(self):
        now = fields.Datetime.now()
        for trip in self:
            if not trip.departure_datetime:
                trip.duration_minutes = 0.0
                trip.duration_hours = 0.0
                continue
            end = trip.return_datetime or (
                now if trip.state not in ('returned', 'closed', 'cancelled')
                else trip.return_datetime or now)
            minutes = max(0.0, (end - trip.departure_datetime)
                          .total_seconds() / 60.0)
            trip.duration_minutes = round(minutes, 2)
            trip.duration_hours = round(minutes / 60.0, 4)

    def action_view_locations(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Trip Locations',
            'res_model': 'vuma.staff.location',
            'view_mode': 'list,form',
            'domain': [('trip_id', '=', self.id)],
            'context': {'default_trip_id': self.id},
        }
