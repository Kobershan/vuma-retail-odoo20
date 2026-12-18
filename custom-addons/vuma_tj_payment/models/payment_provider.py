# -*- coding: utf-8 -*-
"""Transaction Junction hosted-payment provider configuration and API plumbing."""
import datetime

import requests

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from ..const import (
    TJ_DEFAULT_BASE_URL,
    TJ_ENDPOINTS,
    TJ_PAYMENT_METHOD,
    TJ_SUPPORTED_CURRENCY,
)

class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    code = fields.Selection(
        selection_add=[("tj", "Transaction Junction")],
        ondelete={"tj": "set default"},
    )

    tj_base_url = fields.Char(
        string="TJ API Base URL",
        default=TJ_DEFAULT_BASE_URL,
        required_if_provider="tj",
        help="Base URL of the Transaction Junction (IMBEKO) gateway, for example "
             "https://uat-pg-api.transactionjunction.com/uat or "
             "https://pg-api.transactionjunction.com.",
    )
    tj_client_id = fields.Char(
        string="TJ Client ID",
        required_if_provider="tj",
        copy=False,
        help="Client id issued by Transaction Junction for the OAuth2 client credentials flow.",
    )
    tj_client_secret = fields.Char(
        string="TJ Client Secret",
        required_if_provider="tj",
        copy=False,
        help="Client secret issued by Transaction Junction for the OAuth2 client credentials flow.",
    )
    tj_merchant_id = fields.Char(
        string="TJ Merchant ID",
        copy=False,
        help="UUID of the Transaction Junction merchant profile used for hosted payments.",
    )
    tj_store_id = fields.Char(
        string="TJ Store ID",
        copy=False,
        help="Optional TJ store identifier used for hosted payments.",
    )
    tj_webhook_secret = fields.Char(
        string="TJ Webhook Secret",
        copy=False,
        help="Shared secret configured on the Transaction Junction webhook endpoint.",
    )
    tj_pos_api_url = fields.Char(
        string="TJ POS API URL",
        default="http://localhost:20001/tjpos/v1",
        copy=False,
        help="Base URL of the local Transaction Junction Junction@POS REST API.",
    )
    tj_access_token = fields.Char(
        string="TJ Access Token",
        readonly=False,
        copy=False,
        store=True,
        help="Cached OAuth2 access token for the Transaction Junction gateway.",
    )
    tj_token_expires_at = fields.Datetime(
        string="TJ Access Token Expires At",
        readonly=False,
        copy=False,
        store=True,
    )

    # === FEATURE SUPPORT === #
    # The generic behaviour of the payment engine is kept; Transaction Junction
    # hosted payments never tokenize or capture manually.

    # === SETUP === #

    @api.model
    def _setup_provider(self, provider_code, **kwargs):
        if provider_code == "tj":
            providers = self.env["payment.provider"].sudo().search([("code", "=", "tj")])
            for provider in providers:
                if not provider.payment_method_ids:
                    payment_method = self.env["payment.method"].sudo().create({
                        "name": "Card",
                        "code": "card",
                        "provider_id": provider.id,
                        "image": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
                        "support_tokenization": False,
                        "support_manual_capture": "none",
                        "support_refund": "full_only",
                        "allow_amount_selection": False,
                        "sequence": 1000,
                    })
                    payment_method.active = True
            for provider in providers:
                provider._activate_default_pms()
        return super()._setup_provider(provider_code, **kwargs)

    # === CURRENCIES / DEFAULTS === #

    def _get_supported_currencies(self):
        self.ensure_one()
        if self.code != "tj":
            return super()._get_supported_currencies()
        return self.env["res.currency"].sudo().search([("name", "=", "ZAR")])

    def _get_default_payment_method_codes(self):
        self.ensure_one()
        if self.code != "tj":
            return super()._get_default_payment_method_codes()
        return {"card"}

    # === API REQUEST BUILDERS === #

    def _build_request_url(self, endpoint, **kwargs):
        if self.code != "tj":
            return super()._build_request_url(endpoint, **kwargs)
        base_url = self.tj_base_url or TJ_DEFAULT_BASE_URL
        return f"{str(base_url).rstrip('/')}/{str(endpoint).lstrip('/')}"

    def _build_request_headers(self, method, endpoint, payload, **kwargs):
        if self.code != "tj":
            return super()._build_request_headers(method, endpoint, payload, **kwargs)
        headers = {"Content-Type": "application/json"}
        try:
            access_token = self._tj_get_access_token()
        except Exception:
            access_token = None
        headers["Authorization"] = f"Bearer {access_token}" if access_token else ""
        return headers

    def _build_request_auth(self, **kwargs):
        if self.code != "tj":
            return super()._build_request_auth(**kwargs)
        return tuple()

    def _parse_response_content(self, response, **kwargs):
        if self.code != "tj":
            return super()._parse_response_content(response, **kwargs)
        return response.json()

    # === TOKEN MANAGEMENT === #

    def _tj_get_access_token(self):
        self.ensure_one()
        now = fields.Datetime.now()
        token = self.tj_access_token
        expires_at = self.tj_token_expires_at
        if token and expires_at and now < expires_at:
            return token
        response = requests.post(
            f"{str(self.tj_base_url or TJ_DEFAULT_BASE_URL).rstrip('/')}/{TJ_ENDPOINTS['token']}",
            data={
                "grant_type": "client_credentials",
                "client_id": self.tj_client_id or "",
                "client_secret": self.tj_client_secret or "",
            },
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        access_token = payload.get("access_token")
        expires_in = int(payload.get("expires_in") or 1800)
        self.sudo().write({
            "tj_access_token": access_token,
            "tj_token_expires_at": fields.Datetime.now() + datetime.timedelta(seconds=max(expires_in - 60, 0)),
        })
        return access_token
