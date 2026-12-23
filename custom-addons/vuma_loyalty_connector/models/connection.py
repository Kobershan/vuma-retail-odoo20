# -*- coding: utf-8 -*-
"""HTTP client for the separate Vuma Loyalty multi-tenant service."""
import json
import logging

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class VumaLoyaltyConnection(models.Model):
    _name = 'vuma.loyalty.connection'
    _description = 'Vuma Loyalty Service Connection (Store Tenant)'
    _order = 'sequence, name, id'

    name = fields.Char(string='Store / Tenant Name', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Vuma Retail Company', required=True,
        default=lambda self: self.env.company,
        help="The Vuma Retail company whose documents use this connection by default.")
    base_url = fields.Char(
        string='Vuma Loyalty Base URL', required=True,
        default=lambda self: self.env['ir.config_parameter'].sudo().get_param(
            'vuma_loyalty_connector.base_url', 'http://127.0.0.1:8075'),
        help="The address of the standalone Vuma Loyalty service, for example "
             "https://loyalty.example.com. Do not include /api/v1.")
    api_key = fields.Char(
        string='Tenant API Key', required=True, copy=False,
        groups='base.group_system',
        help="The store tenant's own Vuma Loyalty API key (starts with vl_live_). "
             "Every API call is scoped to this tenant.")
    timeout_seconds = fields.Integer(string='Timeout (seconds)', default=10)
    last_check_at = fields.Datetime(string='Last Connection Test', readonly=True)
    last_check_status = fields.Char(string='Last Connection Result', readonly=True)
    last_tenant_name = fields.Char(string='Remote Tenant', readonly=True)
    last_plan_name = fields.Char(string='Remote Plan', readonly=True)
    last_subscription_state = fields.Char(string='Remote Subscription', readonly=True)
    last_is_entitled = fields.Boolean(string='Remote Rewards Active', readonly=True)
    last_channels = fields.Char(string='Remote Channels', readonly=True)
    outbox_ids = fields.One2many(
        'vuma.loyalty.outbox', 'connection_id', string='Queued Events')

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------
    @api.model
    def _vuma_find_for_company(self, company):
        if not company:
            return self.env['vuma.loyalty.connection']
        return self.sudo().search([
            ('company_id', '=', company.id), ('active', '=', True),
        ], order='sequence, id', limit=1)

    @api.model
    def _vuma_find_for_website(self, website):
        if not website:
            return self.env['vuma.loyalty.connection']
        return (
            website.sudo().vuma_loyalty_connection_id
            or self._vuma_find_for_company(website.company_id)
        )

    @api.model
    def _vuma_find_for_pos(self, config):
        if not config:
            return self.env['vuma.loyalty.connection']
        return (
            config.sudo().vuma_loyalty_connection_id
            or self._vuma_find_for_company(config.company_id)
        )

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    def _vuma_request(self, method, path, payload=None, params=None, timeout=None):
        self.ensure_one()
        base = (self.base_url or '').strip().rstrip('/')
        if not base:
            raise UserError(_("Set the Vuma Loyalty Base URL on connection '%s'.", self.name))
        if base.endswith('/api/v1'):
            base = base[:-len('/api/v1')]
        url = base + path
        headers = {
            'Authorization': 'Bearer %s' % (self.sudo().api_key or '').strip(),
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'VumaRetail-Connector/1.0',
        }
        request_timeout = timeout or self.timeout_seconds or 10
        try:
            response = requests.request(
                method.upper(), url, headers=headers,
                json=payload if payload is not None else None,
                params=params, timeout=request_timeout)
        except requests.RequestException as exc:
            _logger.warning("Vuma Loyalty request failed %s %s: %s", method, url, exc)
            raise UserError(_(
                "Could not reach the Vuma Loyalty service at %(url)s: %(error)s",
                url=base, error=exc))
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code >= 400 or (isinstance(data, dict) and data.get('ok') is False):
            error = data.get('error') if isinstance(data, dict) else None
            if isinstance(error, dict):
                message = error.get('message') or error.get('code') or response.text[:200]
                code = error.get('code')
            else:
                message = response.text[:300] or ('HTTP %s' % response.status_code)
                code = None
            _logger.info("Vuma Loyalty API error %s %s (HTTP %s, %s): %s",
                         method, path, response.status_code, code, message)
            raise UserError(_("Vuma Loyalty: %s", message))
        if not isinstance(data, dict):
            raise UserError(_("Vuma Loyalty returned an unexpected response."))
        return data

    # ------------------------------------------------------------------
    # Tenant and member operations
    # ------------------------------------------------------------------
    def get_tenant_info(self):
        self.ensure_one()
        return self._vuma_request('GET', '/api/v1/tenant').get('tenant') or {}

    def resolve_member(self, external_customer_id, name=None, email=None, phone=None,
                       birthday=None, create=True, purchase_amount=0.0, channel='pos'):
        self.ensure_one()
        payload = {
            'external_customer_id': str(external_customer_id),
            'name': name or None,
            'email': email or None,
            'phone': phone or None,
            'birthday': str(birthday) if birthday else None,
            'create': bool(create),
            'purchase_amount': float(purchase_amount or 0.0),
            'channel': channel,
        }
        return self._vuma_request('POST', '/api/v1/members/resolve', payload=payload).get('member') or {}

    def lookup_member(self, external_customer_id, purchase_amount=0.0, channel='pos'):
        self.ensure_one()
        return self._vuma_request('GET', '/api/v1/members/lookup', params={
            'external_customer_id': str(external_customer_id),
            'purchase_amount': float(purchase_amount or 0.0),
            'channel': channel,
        }).get('member') or {}

    def quote_redemption(self, external_customer_id, purchase_amount, channel='pos', points=None):
        self.ensure_one()
        payload = {
            'external_customer_id': str(external_customer_id),
            'purchase_amount': float(purchase_amount or 0.0),
            'channel': channel,
        }
        if points is not None:
            payload['points'] = float(points)
        return self._vuma_request('POST', '/api/v1/redemptions/quote', payload=payload)

    def earn(self, external_customer_id, amount, source_model, source_id, source_ref=None,
             channel='pos', customer=None, description=None):
        self.ensure_one()
        customer = customer or {}
        payload = {
            'external_customer_id': str(external_customer_id),
            'amount': float(amount or 0.0),
            'name': customer.get('name'),
            'email': customer.get('email'),
            'phone': customer.get('phone'),
            'birthday': str(customer['birthday']) if customer.get('birthday') else None,
            'channel': channel,
            'source_model': source_model,
            'source_id': str(source_id),
            'source_ref': source_ref,
            'description': description,
        }
        return self._vuma_request('POST', '/api/v1/transactions/earn', payload=payload)

    def redeem(self, external_customer_id, points, purchase_amount, source_model, source_id,
               source_ref=None, channel='pos', expected_value=None, description=None):
        self.ensure_one()
        payload = {
            'external_customer_id': str(external_customer_id),
            'points': float(points or 0.0),
            'purchase_amount': float(purchase_amount or 0.0),
            'channel': channel,
            'source_model': source_model,
            'source_id': str(source_id),
            'source_ref': source_ref,
            'description': description,
        }
        if expected_value is not None:
            payload['expected_value'] = float(expected_value)
        return self._vuma_request('POST', '/api/v1/transactions/redeem', payload=payload)

    def reverse_earn(self, original_source_model, original_source_id, refund_amount,
                     source_model, source_id, source_ref=None, external_customer_id=None,
                     description=None):
        self.ensure_one()
        payload = {
            'original_source_model': original_source_model,
            'original_source_id': str(original_source_id),
            'refund_amount': float(refund_amount or 0.0),
            'source_model': source_model,
            'source_id': str(source_id),
            'source_ref': source_ref,
            'external_customer_id': str(external_customer_id) if external_customer_id else None,
            'description': description,
        }
        return self._vuma_request('POST', '/api/v1/transactions/earn/reverse', payload=payload)

    def return_redemption(self, original_source_model, original_source_id, source_model,
                          source_id, source_ref=None, external_customer_id=None,
                          description=None):
        self.ensure_one()
        payload = {
            'original_source_model': original_source_model,
            'original_source_id': str(original_source_id),
            'source_model': source_model,
            'source_id': str(source_id),
            'source_ref': source_ref,
            'external_customer_id': str(external_customer_id) if external_customer_id else None,
            'description': description,
        }
        return self._vuma_request('POST', '/api/v1/transactions/redeem/return', payload=payload)

    def get_transactions(self, external_customer_id, limit=100):
        self.ensure_one()
        return self._vuma_request('GET', '/api/v1/transactions', params={
            'external_customer_id': str(external_customer_id), 'limit': int(limit)})

    # ------------------------------------------------------------------
    # Outbox: asynchronous earning/reversal events
    # ------------------------------------------------------------------
    def _vuma_queue_event(self, operation, payload):
        self.ensure_one()
        return self.env['vuma.loyalty.outbox'].sudo().create({
            'connection_id': self.id,
            'operation': operation,
            'payload': json.dumps(payload, default=str),
            'state': 'pending',
        })

    def _vuma_send_or_queue(self, operation, payload):
        """Try immediately, queue for retry if Vuma Loyalty is unreachable.

        Used for earning and reversals on sales that must not be blocked by an
        integration outage. Redemptions stay synchronous because the customer
        is receiving value right now.
        """
        self.ensure_one()
        method_name = {
            'earn': 'earn',
            'reverse_earn': 'reverse_earn',
            'return_redemption': 'return_redemption',
        }[operation]
        try:
            return getattr(self, method_name)(**payload), None
        except UserError as exc:
            if "Could not reach the Vuma Loyalty service" in str(exc):
                _logger.warning("Vuma Loyalty %s queued for %s: %s", operation, self.name, exc)
                event = self._vuma_queue_event(operation, payload)
                return None, event
            # Business refusals (not enrolled, channel not in plan, member limit,
            # value mismatch) will not be fixed by retrying the same event.
            _logger.info("Vuma Loyalty %s refused for %s: %s", operation, self.name, exc)
            return None, None

    # ------------------------------------------------------------------
    # UI actions
    # ------------------------------------------------------------------
    def action_test_connection(self):
        self.ensure_one()
        now = fields.Datetime.now()
        try:
            tenant = self.get_tenant_info()
        except UserError as exc:
            self.sudo().write({
                'last_check_at': now,
                'last_check_status': str(exc)[:250],
                'last_is_entitled': False,
                'last_channels': False,
            })
            raise
        channels = tenant.get('channels') or {}
        enabled = ', '.join(name for name, allowed in channels.items() if allowed) or 'none'
        self.sudo().write({
            'last_check_at': now,
            'last_check_status': 'OK',
            'last_tenant_name': tenant.get('name'),
            'last_plan_name': (tenant.get('plan') or {}).get('name'),
            'last_subscription_state': tenant.get('subscription_state'),
            'last_is_entitled': bool(tenant.get('is_entitled')),
            'last_channels': enabled,
        })
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Vuma Loyalty connection OK'),
                'message': _(
                    "%(tenant)s · %(plan)s plan · %(state)s · channels: %(channels)s",
                    tenant=tenant.get('name'), plan=(tenant.get('plan') or {}).get('name'),
                    state=tenant.get('subscription_state'), channels=enabled),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_open_outbox(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Queued Loyalty Events'),
            'res_model': 'vuma.loyalty.outbox',
            'view_mode': 'list,form',
            'domain': [('connection_id', '=', self.id)],
            'context': {'default_connection_id': self.id},
        }

    # ------------------------------------------------------------------
    # POS RPC helpers (proxied to Vuma Loyalty)
    # ------------------------------------------------------------------
    @staticmethod
    def _vuma_partner_customer(partner):
        partner = (partner.commercial_partner_id or partner).sudo()
        return str(partner.id), {
            'name': partner.name,
            'email': partner.email,
            'phone': partner.phone or (partner.mobile if 'mobile' in partner._fields else ''),
            'birthday': partner.vuma_birthday if 'vuma_birthday' in partner._fields else None,
        }

    @api.model
    def pos_get_wallet_info(self, config_id, partner_id, order_total=0.0):
        config = self.env['pos.config'].sudo().browse(int(config_id or 0)).exists()
        partner = self.env['res.partner'].sudo().browse(int(partner_id or 0)).exists()
        result = {
            'enabled': False,
            'reason': '',
            'points_balance': 0.0,
            'max_redeem_points': 0.0,
            'max_redeem_value': 0.0,
            'point_value': 0.0,
            'product_id': self.env.ref(
                'vuma_loyalty_connector.product_vuma_loyalty_redemption',
                raise_if_not_found=False).id,
        }
        if not config or not partner:
            result['reason'] = _("Select a customer before using Vuma Loyalty.")
            return result
        connection = self._vuma_find_for_pos(config)
        if not connection:
            result['reason'] = _("Vuma Loyalty is not configured for this till. Ask an administrator to set up a connection.")
            return result
        try:
            tenant = connection.get_tenant_info()
            channels = tenant.get('channels') or {}
            if not channels.get('pos'):
                reasons = tenant.get('channel_reasons') or {}
                result['reason'] = reasons.get('pos') or _("In-store rewards are not enabled for this store.")
                return result
            ext, customer = self._vuma_partner_customer(partner)
            auto_enrol = bool(tenant.get('auto_enrol'))
            member = connection.resolve_member(
                ext, name=customer.get('name'), email=customer.get('email'),
                phone=customer.get('phone'), birthday=customer.get('birthday'),
                create=auto_enrol, purchase_amount=float(order_total or 0.0), channel='pos')
        except UserError as exc:
            result['reason'] = str(exc)
            return result
        quote = member.get('quote') or {}
        result.update({
            'enabled': True,
            'member_name': member.get('name') or partner.name,
            'member_code': member.get('member_code'),
            'tier_name': (member.get('tier') or {}).get('name') or '',
            'shop_name': member.get('store_name') or tenant.get('name') or connection.name,
            'points_balance': float((member.get('wallet') or {}).get('points_balance') or 0.0),
            'max_redeem_points': float(quote.get('max_redeem_points') or quote.get('max_points') or 0.0),
            'max_redeem_value': float(quote.get('max_redeem_value') or quote.get('max_value') or 0.0),
            'point_value': float(quote.get('point_value') or 0.0),
            'min_redemption_points': float(quote.get('min_redemption_points') or 0.0),
            'max_redemption_percent': float(quote.get('max_redemption_percent') or 0.0),
        })
        return result

    @api.model
    def pos_quote_redemption(self, config_id, partner_id, points, order_total=0.0):
        config = self.env['pos.config'].sudo().browse(int(config_id or 0)).exists()
        partner = self.env['res.partner'].sudo().browse(int(partner_id or 0)).exists()
        connection = self._vuma_find_for_pos(config) if config else self.env['vuma.loyalty.connection']
        try:
            if not connection:
                raise UserError(_("Vuma Loyalty is not configured for this till."))
            if not partner:
                raise UserError(_("Select a customer before using Vuma Loyalty."))
            ext, _customer = self._vuma_partner_customer(partner)
            quote = connection.quote_redemption(
                ext, float(order_total or 0.0), channel='pos', points=float(points or 0.0))
            return {
                'ok': True,
                'points': float(quote.get('points') or quote.get('max_redeem_points') or 0.0),
                'value': float(quote.get('value') or quote.get('max_redeem_value') or 0.0),
                'point_value': float(quote.get('point_value') or 0.0),
            }
        except UserError as exc:
            return {'ok': False, 'error': str(exc)}
