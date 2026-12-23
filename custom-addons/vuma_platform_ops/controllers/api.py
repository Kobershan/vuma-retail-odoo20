# -*- coding: utf-8 -*-
"""Mobile device registration API for the Android app."""
import json

from odoo import http
from odoo.http import request


class VumaDeviceApi(http.Controller):

    def _json(self, data, status=200):
        return request.make_response(
            json.dumps(data, default=str),
            headers=[('Content-Type', 'application/json')],
            status=status)

    def _body(self):
        try:
            return json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except Exception:
            return {}

    @http.route('/vuma/mobile/devices/register', type='http', auth='public',
                methods=['POST'], csrf=False)
    def register_device(self, **kw):
        user = request.env.user
        if user._is_public():
            return self._json({'ok': False, 'error': 'Authentication required'}, 401)
        data = self._body()
        device_id = (data.get('device_id') or '').strip()
        if not device_id:
            return self._json({'ok': False, 'error': 'device_id is required'}, 400)
        device = request.env['vuma.mobile.device'].sudo().search(
            [('device_id', '=', device_id)], limit=1)
        vals = {
            'device_id': device_id,
            'name': data.get('name') or device_id,
            'user_id': user.id,
            'company_id': user.company_id.id,
            'platform': data.get('platform') or 'android',
            'app_version': data.get('app_version') or '',
            'push_token': data.get('push_token') or False,
            'last_seen': fields_now(),
        }
        if device:
            device.sudo().write(vals)
        else:
            device = request.env['vuma.mobile.device'].sudo().create(vals)
        return self._json({
            'ok': True,
            'device_id': device.id,
            'wipe_requested': device.wipe_requested,
        })

    @http.route('/vuma/mobile/devices/heartbeat', type='http', auth='public',
                methods=['POST'], csrf=False)
    def heartbeat(self, **kw):
        user = request.env.user
        if user._is_public():
            return self._json({'ok': False, 'error': 'Authentication required'}, 401)
        data = self._body()
        device = request.env['vuma.mobile.device'].sudo().search([
            ('device_id', '=', (data.get('device_id') or '').strip()),
            ('user_id', '=', user.id)], limit=1)
        if not device:
            return self._json({'ok': False, 'error': 'Unknown device'}, 404)
        device.sudo().write({
            'last_seen': fields_now(),
            'app_version': data.get('app_version') or device.app_version,
        })
        return self._json({
            'ok': True,
            'wipe_requested': device.wipe_requested,
        })


def fields_now():
    from odoo import fields
    return fields.Datetime.now()
