# -*- coding: utf-8 -*-
"""Route plans for drivers and sales representatives plus live vehicle tracking."""
from collections import defaultdict

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


ROUTE_STATE_LABELS = {
    'draft': 'Draft',
    'planned': 'Planned',
    'in_progress': 'In Progress',
    'completed': 'Completed',
    'cancelled': 'Cancelled',
}


def vuma_partner_address(partner, delivery=True):
    """Best address string for a customer / delivery stop."""
    if not partner:
        return ''
    if delivery:
        street = partner.vuma_delivery_street or partner.street or ''
        street2 = partner.vuma_delivery_street2 or partner.street2 or ''
        city = partner.vuma_delivery_city or partner.city or ''
        zip_code = partner.vuma_delivery_zip or partner.zip or ''
    else:
        street = partner.street or ''
        street2 = partner.street2 or ''
        city = partner.city or ''
        zip_code = partner.zip or ''
    return ', '.join(part.strip() for part in (
        street, street2, city, zip_code) if part and part.strip())


def vuma_partner_contact(partner):
    if not partner:
        return '', ''
    name = partner.vuma_delivery_contact_name or partner.name or ''
    phone = (
        partner.vuma_delivery_contact_phone
        or partner.phone
        or getattr(partner, 'mobile', False)
        or ''
    )
    return name, phone


class ResPartnerRouteLocation(models.Model):
    _inherit = 'res.partner'

    vuma_route_latitude = fields.Float(
        string='Route Latitude', digits=(10, 7),
        help='Optional GPS latitude for route planning and map navigation.')
    vuma_route_longitude = fields.Float(
        string='Route Longitude', digits=(10, 7),
        help='Optional GPS longitude for route planning and map navigation.')


class VumaRoutePlan(models.Model):
    _name = 'vuma.route.plan'
    _description = 'Customer Route Plan'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'user_id', 'vehicle')

    name = fields.Char(
        string='Route Reference', default=lambda self: _('New'),
        readonly=True, copy=False, required=True)
    date = fields.Date(
        string='Route Date', default=fields.Date.context_today,
        required=True, index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company,
        required=True, index=True)
    user_id = fields.Many2one(
        'res.users', string='Driver / Representative', required=True,
        default=lambda self: self.env.user, index=True)
    role = fields.Selection(
        [('rep', 'Sales Representative'), ('driver', 'Driver')],
        string='Role', default='rep', required=True)
    vehicle = fields.Char(string='Vehicle')
    town = fields.Char(
        string='Town / Area',
        help='Used by Load Customers to pull matching customers into the route.')
    state = fields.Selection(
        [('draft', 'Draft'), ('planned', 'Planned'),
         ('in_progress', 'In Progress'), ('completed', 'Completed'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True, index=True)
    started_at = fields.Datetime(
        string='Started At', readonly=True, copy=False)
    completed_at = fields.Datetime(
        string='Completed At', readonly=True, copy=False)
    notes = fields.Text(string='Notes')
    stop_ids = fields.One2many(
        'vuma.route.stop', 'plan_id', string='Route Stops', copy=True)
    stop_count = fields.Integer(
        string='Stops', compute='_compute_progress')
    completed_count = fields.Integer(
        string='Completed', compute='_compute_progress')
    progress = fields.Float(
        string='Progress %', compute='_compute_progress')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.route.plan') or _('New')
        return super().create(vals_list)

    @api.depends('stop_ids.state')
    def _compute_progress(self):
        for plan in self:
            stops = plan.stop_ids
            plan.stop_count = len(stops)
            done = len(stops.filtered(
                lambda stop: stop.state in ('completed', 'skipped')))
            plan.completed_count = done
            plan.progress = (
                done * 100.0 / len(stops)) if stops else 0.0

    def action_plan(self):
        self.write({'state': 'planned'})
        return True

    def action_start(self):
        for plan in self:
            if plan.state not in ('draft', 'planned'):
                raise UserError(_('Only a planned route can be started.'))
            plan.write({
                'state': 'in_progress',
                'started_at': plan.started_at or fields.Datetime.now(),
            })
        return True

    def action_complete(self):
        for plan in self:
            if plan.state == 'cancelled':
                raise UserError(_('A cancelled route cannot be completed.'))
            now = fields.Datetime.now()
            plan.write({
                'state': 'completed',
                'started_at': plan.started_at or now,
                'completed_at': now,
            })
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True

    def action_load_customers(self):
        """Pull active customers into the route, optionally by town."""
        for plan in self:
            domain = [
                ('customer_rank', '>', 0),
                ('active', '=', True),
                '|', ('company_id', '=', False),
                ('company_id', '=', plan.company_id.id),
            ]
            if plan.town:
                domain.append(('city', 'ilike', plan.town))
            partners = self.env['res.partner'].search(
                domain, order='city, name, id', limit=100)
            existing = plan.stop_ids.mapped('partner_id').ids
            sequence = max(plan.stop_ids.mapped('sequence') or [0]) + 10
            commands = []
            for partner in partners:
                if partner.id in existing:
                    continue
                commands.append(Command.create({
                    'partner_id': partner.id,
                    'sequence': sequence,
                    'state': 'pending',
                }))
                sequence += 10
            if commands:
                plan.write({'stop_ids': commands})
        return True

    def action_vuma_stop(self, stop_id, action, user=None, notes=None):
        self.ensure_one()
        stop = self.stop_ids.filtered(
            lambda item: item.id == int(stop_id or 0))[:1]
        if not stop:
            raise UserError(_('Route stop not found.'))
        action = (action or '').strip().lower()
        if action in ('arrive', 'complete', 'skip') \
                and self.state in ('draft', 'planned'):
            self.action_start()
        now = fields.Datetime.now()
        actor = user or self.env.user
        if action == 'arrive':
            stop.write({
                'state': 'arrived',
                'arrived_at': stop.arrived_at or now,
            })
        elif action == 'complete':
            vals = {
                'state': 'completed',
                'completed_at': now,
                'completed_by_id': actor.id,
            }
            if notes:
                vals['notes'] = notes
            stop.write(vals)
        elif action == 'skip':
            vals = {
                'state': 'skipped',
                'completed_at': now,
                'completed_by_id': actor.id,
            }
            if notes:
                vals['notes'] = notes
            stop.write(vals)
        elif action in ('reset', 'pending'):
            stop.write({
                'state': 'pending',
                'arrived_at': False,
                'completed_at': False,
                'completed_by_id': False,
            })
        else:
            raise UserError(_('Unsupported stop action: %s', action))
        if self.stop_ids and all(
                stop.state in ('completed', 'skipped')
                for stop in self.stop_ids):
            if self.state not in ('completed', 'cancelled'):
                self.action_complete()
        return stop

    def _vuma_route_payload(self):
        self.ensure_one()
        stops = []
        stop_records = self.stop_ids.sorted(
            lambda stop: (stop.sequence or 10, stop.id))
        for index, stop in enumerate(stop_records, start=1):
            partner = stop.partner_id
            stops.append({
                'id': stop.id,
                'sequence': stop.sequence or index,
                'partner_id': partner.id or False,
                'customer': partner.display_name or '',
                'address': stop.address or '',
                'contact_name': stop.contact_name or '',
                'contact_phone': stop.contact_phone or '',
                'latitude': stop.latitude or 0.0,
                'longitude': stop.longitude or 0.0,
                'planned_time': stop.planned_time,
                'state': stop.state,
                'notes': stop.notes or '',
            })
        current_index = 0
        for index, stop in enumerate(stops, start=1):
            if stop['state'] in ('pending', 'arrived'):
                current_index = index
                break
        return {
            'kind': 'plan',
            'id': self.id,
            'plan_id': self.id,
            'name': self.name,
            'date': self.date,
            'state': self.state,
            'role': self.role,
            'user_id': self.user_id.id,
            'user_name': self.user_id.name or '',
            'vehicle': self.vehicle or '',
            'company': self.company_id.name or '',
            'vehicle_plate': self.vehicle or '',
            'total_stops': len(stops),
            'completed_stops': len([
                stop for stop in stops
                if stop['state'] in ('completed', 'skipped')]),
            'current_stop_index': current_index,
            'notes': self.notes or '',
            'started_at': self.started_at,
            'completed_at': self.completed_at,
            'stops': stops,
        }


class VumaRouteStop(models.Model):
    _name = 'vuma.route.stop'
    _description = 'Customer Route Stop'
    _order = 'plan_id, sequence, id'

    plan_id = fields.Many2one(
        'vuma.route.plan', string='Route Plan', required=True,
        ondelete='cascade', index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, index=True)
    address = fields.Char(
        string='Address', compute='_compute_partner_info',
        store=True, readonly=True)
    contact_name = fields.Char(
        string='Contact Name', compute='_compute_partner_info',
        store=True, readonly=True)
    contact_phone = fields.Char(
        string='Contact Phone', compute='_compute_partner_info',
        store=True, readonly=True)
    latitude = fields.Float(
        string='Latitude', compute='_compute_partner_info',
        store=True, readonly=True, digits=(10, 7))
    longitude = fields.Float(
        string='Longitude', compute='_compute_partner_info',
        store=True, readonly=True, digits=(10, 7))
    planned_time = fields.Datetime(string='Planned Time')
    state = fields.Selection(
        [('pending', 'Pending'), ('arrived', 'Arrived'),
         ('completed', 'Completed'), ('skipped', 'Skipped')],
        string='Status', default='pending', required=True, tracking=True)
    arrived_at = fields.Datetime(string='Arrived At', readonly=True, copy=False)
    completed_at = fields.Datetime(
        string='Completed At', readonly=True, copy=False)
    completed_by_id = fields.Many2one(
        'res.users', string='Completed By', readonly=True, copy=False)
    notes = fields.Char(string='Notes')

    @api.depends('partner_id', 'partner_id.vuma_route_latitude',
                 'partner_id.vuma_route_longitude')
    def _compute_partner_info(self):
        for stop in self:
            partner = stop.partner_id
            stop.address = vuma_partner_address(partner, delivery=True)
            name, phone = vuma_partner_contact(partner)
            stop.contact_name = name
            stop.contact_phone = phone
            stop.latitude = partner.vuma_route_latitude if partner else 0.0
            stop.longitude = partner.vuma_route_longitude if partner else 0.0


class VumaDeliveryTripRoute(models.Model):
    _inherit = 'vuma.delivery.trip'

    def _vuma_route_payload(self):
        self.ensure_one()
        pickings = self.picking_ids.sorted(
            lambda picking: (picking.vuma_route_sequence or 9999, picking.id))
        stops = []
        for index, picking in enumerate(pickings, start=1):
            partner = picking.partner_id
            contact_name, contact_phone = vuma_partner_contact(partner)
            if picking.state == 'cancel':
                stop_state = 'skipped'
            elif picking.state == 'done' or picking.vuma_pod_state in (
                    'captured', 'waived'):
                stop_state = 'completed'
            elif picking.vuma_delivery_started:
                stop_state = 'arrived'
            else:
                stop_state = 'pending'
            latitude = 0.0
            longitude = 0.0
            if partner and partner.vuma_route_latitude \
                    and partner.vuma_route_longitude:
                latitude = partner.vuma_route_latitude
                longitude = partner.vuma_route_longitude
            elif picking.vuma_pod_latitude or picking.vuma_pod_longitude:
                latitude = picking.vuma_pod_latitude
                longitude = picking.vuma_pod_longitude
            stops.append({
                'id': picking.id,
                'sequence': picking.vuma_route_sequence or index,
                'partner_id': partner.id or False,
                'customer': partner.display_name or '',
                'address': vuma_partner_address(partner, delivery=True),
                'contact_name': contact_name,
                'contact_phone': contact_phone,
                'latitude': latitude or 0.0,
                'longitude': longitude or 0.0,
                'planned_time': picking.scheduled_date,
                'state': stop_state,
                'picking_id': picking.id,
                'delivery_state': picking.state,
                'pod_state': picking.vuma_pod_state,
                'order_name': picking.origin or '',
                'notes': '',
            })
        if self.state in ('draft', 'loading'):
            route_state = 'planned'
        elif self.state == 'dispatched':
            route_state = 'in_progress'
        elif self.state in ('returned', 'closed'):
            route_state = 'completed'
        elif self.state == 'cancelled':
            route_state = 'cancelled'
        else:
            route_state = self.state
        current_index = 0
        for index, stop in enumerate(stops, start=1):
            if stop['state'] in ('pending', 'arrived'):
                current_index = index
                break
        return {
            'kind': 'trip',
            'id': self.id,
            'trip_id': self.id,
            'name': self.name,
            'date': self.date,
            'state': route_state,
            'role': 'driver',
            'user_id': self.driver_id.id,
            'user_name': self.driver_id.name or '',
            'vehicle': self.vehicle or '',
            'vehicle_plate': self.vehicle or '',
            'company': self.company_id.name or '',
            'town': self.town or '',
            'total_stops': len(stops),
            'completed_stops': len([
                stop for stop in stops
                if stop['state'] in ('completed', 'skipped')]),
            'current_stop_index': current_index,
            'notes': self.notes or '',
            'started_at': self.departure_datetime,
            'completed_at': self.return_datetime,
            'stops': stops,
        }

    def action_vuma_route_action(self, action):
        self.ensure_one()
        action = (action or '').strip().lower()
        if action in ('start', 'dispatch'):
            if self.state in ('draft', 'loading'):
                self.action_dispatch()
        elif action in ('return', 'complete'):
            if self.state == 'dispatched':
                self.action_return()
        elif action == 'cancel':
            self.write({'state': 'cancelled'})
        else:
            raise UserError(_('Unsupported route action: %s', action))
        return True

    def action_vuma_stop(self, stop_id, action, user=None, notes=None):
        self.ensure_one()
        picking = self.picking_ids.filtered(
            lambda item: item.id == int(stop_id or 0))[:1]
        if not picking:
            raise UserError(_('Delivery stop not found.'))
        action = (action or '').strip().lower()
        if action in ('arrive', 'start'):
            if self.state in ('draft', 'loading'):
                self.action_dispatch()
            picking.action_vuma_start_delivery()
        elif action == 'complete':
            raise UserError(_(
                'Capture proof of delivery for %s to complete this stop.',
                picking.name))
        elif action == 'skip':
            raise UserError(_(
                'A delivery stop cannot be skipped. Record a failed delivery '
                'or POD instead.'))
        else:
            raise UserError(_('Unsupported stop action: %s', action))
        return picking


class VumaStaffLocationTracker(models.Model):
    _inherit = 'vuma.staff.location'

    @api.model
    def vuma_tracker_snapshot(self):
        """Data for the back-office vehicle tracker dashboard."""
        company_ids = self.env.companies.ids or [self.env.company.id]
        today = fields.Date.context_today(self.env.user)
        PlotTrip = self.env['vuma.delivery.trip'].sudo()
        PlotPlan = self.env['vuma.route.plan'].sudo()
        trips = PlotTrip.search([
            ('company_id', 'in', company_ids),
            ('state', 'not in', ('closed', 'cancelled')),
            ('date', '>=', fields.Date.add(today, days=-7)),
        ], order='date desc, id desc', limit=200)
        plans = PlotPlan.search([
            ('company_id', 'in', company_ids),
            ('state', 'not in', ('completed', 'cancelled')),
            ('date', '>=', fields.Date.add(today, days=-7)),
        ], order='date desc, id desc', limit=200)
        users = self.env['res.users'].sudo().search([
            ('share', '=', False),
            ('active', '=', True),
            ('company_ids', 'in', company_ids),
        ])
        user_ids = set(
            users.filtered(lambda user: user.vuma_last_location_id).ids)
        user_ids.update(trips.mapped('driver_id').ids)
        user_ids.update(plans.mapped('user_id').ids)
        users = users.filtered(lambda user: user.id in user_ids)
        trips_by_user = defaultdict(list)
        for trip in trips:
            trips_by_user[trip.driver_id.id].append(trip)
        plans_by_user = defaultdict(list)
        for plan in plans:
            plans_by_user[plan.user_id.id].append(plan)
        rows = []
        now = fields.Datetime.now()
        for user in users:
            user_trips = trips_by_user.get(user.id, [])
            user_plans = plans_by_user.get(user.id, [])
            routes = []
            for plan in user_plans:
                routes.append(plan._vuma_route_payload())
            for trip in user_trips:
                routes.append(trip._vuma_route_payload())

            def _route_rank(route):
                state = route.get('state') or ''
                state_rank = {
                    'in_progress': 0, 'planned': 1, 'draft': 2,
                    'completed': 3,
                }.get(state, 4)
                return (state_rank, -int(route.get('id') or 0))
            routes.sort(key=_route_rank)
            current_route = routes[0] if routes else None
            active_trip = user_trips[0] if user_trips else None
            active_plan = user_plans[0] if user_plans else None
            if current_route and current_route.get('kind') == 'trip':
                for trip in user_trips:
                    if trip.id == current_route.get('trip_id'):
                        active_trip = trip
                        break
            if current_route and current_route.get('kind') == 'plan':
                for plan in user_plans:
                    if plan.id == current_route.get('plan_id'):
                        active_plan = plan
                        break
            last = user.vuma_last_location_id
            has_location = bool(
                last and (user.vuma_last_latitude or user.vuma_last_longitude))
            if not has_location:
                # Fall back to the latest ping on one of their active trips.
                trip_ids = [trip.id for trip in user_trips]
                if trip_ids:
                    last = self.sudo().search([
                        ('user_id', '=', user.id),
                        ('trip_id', 'in', trip_ids),
                        ('latitude', '!=', 0),
                        ('longitude', '!=', 0),
                    ], order='recorded_at desc, id desc', limit=1) or last
            latitude = (
                user.vuma_last_latitude if has_location
                else (last.latitude if last else 0.0))
            longitude = (
                user.vuma_last_longitude if has_location
                else (last.longitude if last else 0.0))
            last_seen = user.vuma_last_location_at or (
                last.recorded_at if last else False)
            age_minutes = (
                round((now - last_seen).total_seconds() / 60.0, 1)
                if last_seen else None)
            if user.has_group('vuma_retail_ops.group_vuma_driver'):
                role = 'driver'
                role_label = 'Driver'
            elif user.has_group('vuma_retail_ops.group_vuma_sales_rep'):
                role = 'rep'
                role_label = 'Sales Representative'
            else:
                role = 'staff'
                role_label = 'Staff'
            vehicle = ''
            if active_trip and active_trip.vehicle:
                vehicle = active_trip.vehicle
            elif active_plan and active_plan.vehicle:
                vehicle = active_plan.vehicle
            rows.append({
                'id': user.id,
                'name': user.name or '',
                'login': user.login or '',
                'role': role,
                'role_label': role_label,
                'vehicle': vehicle,
                'latitude': latitude or 0.0,
                'longitude': longitude or 0.0,
                'has_location': bool(latitude or longitude),
                'accuracy': user.vuma_last_location_accuracy or (
                    last.accuracy if last else 0.0),
                'speed': last.speed if last else 0.0,
                'heading': last.heading if last else 0.0,
                'last_seen': last_seen,
                'age_minutes': age_minutes,
                'trip_id': active_trip.id if active_trip else False,
                'trip_name': active_trip.name if active_trip else '',
                'plan_id': active_plan.id if active_plan else False,
                'plan_name': active_plan.name if active_plan else '',
                'route': current_route,
                'route_count': len(routes),
            })
        rows.sort(key=lambda row: (
            not row['has_location'],
            row['age_minutes'] if row['age_minutes'] is not None else 999999,
            (row['name'] or '').lower(),
        ))
        return {
            'ok': True,
            'generated_at': now,
            'users': rows,
        }
