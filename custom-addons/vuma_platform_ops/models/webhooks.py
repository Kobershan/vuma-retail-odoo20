# -*- coding: utf-8 -*-
"""Outbound webhooks with HMAC signature, retries and delivery log."""
import hashlib
import hmac
import json
from datetime import timedelta
import urllib.request

from odoo import _, api, fields, models
from odoo import release

EVENTS = [
    ('invoice.posted', 'Customer Invoice / Credit Note Posted'),
    ('bill.posted', 'Supplier Bill / Refund Posted'),
    ('payment.posted', 'Payment Posted'),
    ('shipment.done', 'Delivery / Transfer Done'),
    ('ticket.created', 'Service Ticket Created'),
]


class VumaWebhookEndpoint(models.Model):
    _name = 'vuma.webhook.endpoint'
    _description = 'Webhook Endpoint'
    _inherit = ['mail.thread']
    _order = 'name, id'

    name = fields.Char(string='Name', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    url = fields.Char(string='Endpoint URL', required=True)
    event = fields.Selection(EVENTS, string='Event', required=True)
    secret = fields.Char(string='Signing Secret')
    active = fields.Boolean(default=True)
    timeout_seconds = fields.Integer(string='Timeout (s)', default=10)
    last_status = fields.Selection(
        [('never', 'Never Sent'), ('sent', 'Last Sent'),
         ('failed', 'Last Failed')],
        string='Last Status', default='never', readonly=True)
    delivery_ids = fields.One2many(
        'vuma.webhook.delivery', 'endpoint_id', string='Deliveries')

    @api.model
    def _vuma_emit(self, event, payload, company=None):
        endpoints = self.search([
            ('event', '=', event), ('active', '=', True),
            '|', ('company_id', '=', False),
            ('company_id', '=', company.id if company else self.env.company.id),
        ])
        Body = self.env['vuma.webhook.delivery']
        for endpoint in endpoints:
            Body.create({
                'endpoint_id': endpoint.id,
                'event': event,
                'payload': json.dumps(payload, default=str),
                'state': 'pending',
                'next_retry': fields.Datetime.now(),
            })
        return endpoints

    def action_test(self):
        for endpoint in self:
            delivery = self.env['vuma.webhook.delivery'].create({
                'endpoint_id': endpoint.id,
                'event': endpoint.event,
                'payload': json.dumps({'test': True, 'endpoint': endpoint.name}),
            })
            delivery.action_send()
        return True


class VumaWebhookDelivery(models.Model):
    _name = 'vuma.webhook.delivery'
    _description = 'Webhook Delivery'
    _order = 'create_date desc, id desc'

    endpoint_id = fields.Many2one(
        'vuma.webhook.endpoint', string='Endpoint', required=True,
        ondelete='cascade', index=True)
    event = fields.Selection(EVENTS, string='Event', required=True)
    payload = fields.Text(string='Payload', required=True)
    state = fields.Selection(
        [('pending', 'Pending'), ('sent', 'Sent'), ('failed', 'Failed'),
         ('dead', 'Dead Letter')],
        string='Status', default='pending', required=True, index=True)
    attempts = fields.Integer(string='Attempts', default=0)
    response_code = fields.Integer(string='HTTP Status')
    response_body = fields.Text(string='Response')
    last_error = fields.Text(string='Last Error')
    next_retry = fields.Datetime(string='Next Retry')

    def _vuma_sign(self, body):
        secret = self.endpoint_id.secret or ''
        return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()

    def action_send(self):
        for delivery in self:
            endpoint = delivery.endpoint_id
            body = delivery.payload or '{}'
            headers = {
                'Content-Type': 'application/json',
                'X-Vuma-Event': delivery.event,
                'X-Vuma-Signature': delivery._vuma_sign(body),
            }
            request = urllib.request.Request(
                endpoint.url, data=body.encode('utf-8'), headers=headers,
                method='POST')
            try:
                with urllib.request.urlopen(
                        request, timeout=endpoint.timeout_seconds or 10) as response:
                    code = response.getcode()
                    text = response.read().decode('utf-8', errors='replace')[:2000]
                delivery.write({
                    'state': 'sent', 'attempts': delivery.attempts + 1,
                    'response_code': code, 'response_body': text,
                    'last_error': False, 'next_retry': False,
                })
                endpoint.last_status = 'sent'
            except Exception as exc:
                attempts = delivery.attempts + 1
                retry = fields.Datetime.now() + timedelta(
                    minutes=min(5 * (2 ** (attempts - 1)), 720))
                delivery.write({
                    'state': 'dead' if attempts >= 5 else 'failed',
                    'attempts': attempts,
                    'last_error': str(exc)[:2000],
                    'next_retry': retry,
                })
                endpoint.last_status = 'failed'
        return True

    @api.model
    def _cron_retry(self):
        due = self.search([
            ('state', 'in', ('pending', 'failed')),
            ('attempts', '<', 5),
            '|', ('next_retry', '=', False),
            ('next_retry', '<=', fields.Datetime.now()),
        ], limit=100)
        due.action_send()
        return len(due)


class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_post(self):
        result = super().action_post()
        for move in self.filtered(lambda m: m.state == 'posted'):
            if move.move_type in ('out_invoice', 'out_refund'):
                event = 'invoice.posted'
            elif move.move_type in ('in_invoice', 'in_refund'):
                event = 'bill.posted'
            else:
                continue
            self.env['vuma.webhook.endpoint']._vuma_emit(event, {
                'id': move.id, 'name': move.name, 'move_type': move.move_type,
                'partner_id': move.partner_id.id,
                'partner_name': move.partner_id.name,
                'amount_total': move.amount_total,
                'currency': move.currency_id.name,
                'company_id': move.company_id.id,
            }, company=move.company_id)
        return result


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def button_validate(self):
        result = super().button_validate()
        for picking in self.filtered(lambda p: p.state == 'done'):
            self.env['vuma.webhook.endpoint']._vuma_emit('shipment.done', {
                'id': picking.id, 'name': picking.name,
                'partner_id': picking.partner_id.id,
                'origin': picking.origin,
                'company_id': picking.company_id.id,
                'date_done': str(picking.date_done),
            }, company=picking.company_id)
        return result


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    def action_post(self):
        result = super().action_post()
        for payment in self.filtered(lambda p: p.state == 'posted'):
            self.env['vuma.webhook.endpoint']._vuma_emit('payment.posted', {
                'id': payment.id, 'name': payment.name,
                'amount': payment.amount,
                'partner_id': payment.partner_id.id,
                'company_id': payment.company_id.id,
            }, company=payment.company_id)
        return result
