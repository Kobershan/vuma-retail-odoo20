# -*- coding: utf-8 -*-
"""Retry queue for loyalty earning and reversal events."""
import json
import logging
from datetime import timedelta

from odoo import _, fields, models

_logger = logging.getLogger(__name__)


class VumaLoyaltyOutbox(models.Model):
    _name = 'vuma.loyalty.outbox'
    _description = 'Vuma Loyalty Queued Event'
    _order = 'id desc'

    connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Connection', required=True,
        ondelete='cascade', index=True)
    operation = fields.Selection(
        [('earn', 'Earn points'), ('reverse_earn', 'Reverse earned points'),
         ('return_redemption', 'Return redeemed points')],
        string='Operation', required=True)
    payload = fields.Text(string='Payload', required=True)
    state = fields.Selection(
        [('pending', 'Pending'), ('done', 'Done'), ('failed', 'Failed')],
        string='Status', default='pending', required=True, index=True)
    attempts = fields.Integer(default=0, readonly=True)
    last_error = fields.Text(string='Last Error', readonly=True)
    next_attempt_at = fields.Datetime(default=fields.Datetime.now)
    processed_at = fields.Datetime(readonly=True)
    created_at = fields.Datetime(default=fields.Datetime.now, readonly=True)

    def _vuma_send(self):
        self.ensure_one()
        connection = self.connection_id.sudo()
        try:
            payload = json.loads(self.payload or '{}')
        except ValueError:
            payload = {}
        method_name = {
            'earn': 'earn',
            'reverse_earn': 'reverse_earn',
            'return_redemption': 'return_redemption',
        }[self.operation]
        result = getattr(connection, method_name)(**payload)
        self.sudo().write({
            'state': 'done',
            'attempts': self.attempts + 1,
            'last_error': False,
            'processed_at': fields.Datetime.now(),
        })
        return result

    def action_retry(self):
        for event in self:
            try:
                event._vuma_send()
            except Exception as exc:  # noqa: BLE001
                event.sudo().write({
                    'attempts': event.attempts + 1,
                    'last_error': str(exc),
                    'state': 'pending' if event.attempts + 1 < 10 else 'failed',
                    'next_attempt_at': fields.Datetime.now() + timedelta(minutes=5),
                })
        return True

    def action_requeue(self):
        self.sudo().write({'state': 'pending', 'next_attempt_at': fields.Datetime.now()})
        return True

    def _cron_process_outbox(self):
        now = fields.Datetime.now()
        events = self.sudo().search([
            ('state', '=', 'pending'),
            '|', ('next_attempt_at', '=', False), ('next_attempt_at', '<=', now),
        ], order='id', limit=100)
        for event in events:
            try:
                event._vuma_send()
            except Exception as exc:  # noqa: BLE001
                attempts = event.attempts + 1
                delay = min(60, 5 * (2 ** min(attempts, 4)))
                event.sudo().write({
                    'attempts': attempts,
                    'last_error': str(exc),
                    'state': 'pending' if attempts < 10 else 'failed',
                    'next_attempt_at': now + timedelta(minutes=delay),
                })
                _logger.info("Vuma Loyalty outbox event %s retry %s failed: %s",
                             event.id, attempts, exc)
        return True
