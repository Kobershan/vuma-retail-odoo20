# -*- coding: utf-8 -*-
"""Nearest-neighbour route stop optimisation."""
import math

from odoo import api, fields, models


def _haversine_km(lat1, lon1, lat2, lon2):
    if not (lat1 and lon1 and lat2 and lon2):
        return 0.0
    radius = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))


class VumaRoutePlan(models.Model):
    _inherit = 'vuma.route.plan'

    vuma_depot_latitude = fields.Float(string='Depot Latitude', digits=(10, 7))
    vuma_depot_longitude = fields.Float(string='Depot Longitude', digits=(10, 7))
    vuma_total_distance_km = fields.Float(
        string='Planned Distance (km)', compute='_compute_route_distance',
        store=True)

    @api.depends('vuma_depot_latitude', 'vuma_depot_longitude',
                 'stop_ids.sequence', 'stop_ids.latitude', 'stop_ids.longitude',
                 'stop_ids.state')
    def _compute_route_distance(self):
        for plan in self:
            stops = plan.stop_ids.sorted(lambda s: (s.sequence, s.id))
            total = 0.0
            cur_lat = plan.vuma_depot_latitude
            cur_lon = plan.vuma_depot_longitude
            for stop in stops:
                if stop.latitude and stop.longitude:
                    total += _haversine_km(cur_lat, cur_lon, stop.latitude, stop.longitude)
                    cur_lat, cur_lon = stop.latitude, stop.longitude
            plan.vuma_total_distance_km = round(total, 2)

    def action_optimise_stops(self):
        for plan in self:
            stops = plan.stop_ids.filtered(lambda s: s.state == 'pending')
            if len(stops) < 2:
                continue
            remaining = list(stops)
            ordered = []
            cur_lat = plan.vuma_depot_latitude
            cur_lon = plan.vuma_depot_longitude
            while remaining:
                if cur_lat and cur_lon:
                    remaining.sort(key=lambda s: _haversine_km(
                        cur_lat, cur_lon, s.latitude, s.longitude))
                else:
                    remaining.sort(key=lambda s: (s.latitude or 0.0, s.longitude or 0.0))
                nxt = remaining.pop(0)
                ordered.append(nxt)
                cur_lat, cur_lon = nxt.latitude, nxt.longitude
            sequence = 10
            ordered_ids = set()
            for stop in ordered:
                stop.sequence = sequence
                ordered_ids.add(stop.id)
                sequence += 10
            for stop in plan.stop_ids.filtered(lambda s: s.id not in ordered_ids):
                stop.sequence = sequence
                sequence += 10
            plan._compute_route_distance()
        return True
