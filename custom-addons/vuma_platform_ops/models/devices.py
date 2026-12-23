# -*- coding: utf-8 -*-
"""Mobile device registry and push notification queue."""
import json
import urllib.request

from odoo import _, api, fields, models


class VumaMobileDevice(models.Model):
    _name = 'vuma.mobile.device'
    _description = 'Mobile Device Registry'
    _inherit = ['mail.thread']
    _order = 'last_seen desc, id desc'
    _sql_constraints = [
        ('device_unique', 'unique(device_id)', 'Device identifier must be unique.'),
    ]

    device_id = fields.Char(string='Device Identifier', required=True, index=True)
    name = fields.Char(string='Device Name')
    user_id = fields.Many2one(
        'res.users', string='Assigned User', ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    platform = fields.Selection(
        [('android', 'Android'), ('ios', 'iOS'), ('web', 'Web / PWA')],
        string='Platform', required=True, default='android')
    app_version = fields.Char(string='App Version')
    push_token = fields.Char(string='Push Token')
    last_seen = fields.Datetime(string='Last Seen')
    active = fields.Boolean(default=True)
    wipe_requested = fields.Boolean(string='Remote Wipe Requested', readonly=True)
    wipe_requested_date = fields.Datetime(string='Wipe Requested On', readonly=True)
    notes = fields.Text(string='Notes')

    def action_request_wipe(self):
        self.write({
            'wipe_requested': True,
            'wipe_requested_date': fields.Datetime.now(),
        })
        return True

    def action_cancel_wipe(self):
        self.write({'wipe_requested': False, 'wipe_requested_date': False})
        return True

    def action_mark_seen(self):
        self.write({'last_seen': fields.Datetime.now()})
        return True


class VumaPushNotification(models.Model):
    _name = 'vuma.push.notification'
    _description = 'Push Notification'
    _order = 'create_date desc, id desc'

    device_id = fields.Many2one(
        'vuma.mobile.device', string='Device', required=True, ondelete='cascade')
    user_id = fields.Many2one(related='device_id.user_id', store=True, readonly=True)
    title = fields.Char(string='Title', required=True)
    body = fields.Text(string='Body')
    payload = fields.Text(string='Data (JSON)')
    state = fields.Selection(
        [('queued', 'Queued'), ('sent', 'Sent'), ('failed', 'Failed')],
        string='Status', default='queued', required=True, index=True)
    attempts = fields.Integer(default=0)
    last_error = fields.Text(string='Last Error')
    sent_date = fields.Datetime(string='Sent On')

    def action_send(self):
        for notification in self:
            device = notification.device_id
            gateway = self.env['ir.config_parameter'].sudo().get_str(
                'vuma_platform.push_url')
            if not device.push_token or not gateway:
                notification.write({
                    'state': 'failed',
                    'attempts': notification.attempts + 1,
                    'last_error': _('Push gateway or device token is not configured.'),
                })
                continue
            body = json.dumps({
                'to': device.push_token,
                'title': notification.title,
                'body': notification.body or '',
                'data': json.loads(notification.payload) if notification.payload else {},
            })
            request = urllib.request.Request(
                gateway, data=body.encode('utf-8'),
                headers={'Content-Type': 'application/json'}, method='POST')
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    response.read()
                notification.write({
                    'state': 'sent',
                    'attempts': notification.attempts + 1,
                    'sent_date': fields.Datetime.now(),
                    'last_error': False,
                })
            except Exception as exc:
                notification.write({
                    'state': 'failed',
                    'attempts': notification.attempts + 1,
                    'last_error': str(exc)[:1000],
                })
        return True

    @api.model
    def _cron_retry_push(self):
        notifications = self.search([
            ('state', 'in', ('queued', 'failed')), ('attempts', '<', 3)])
        notifications.action_send()
        return len(notifications)
