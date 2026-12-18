# -*- coding: utf-8 -*-
"""Transaction Junction hosted-payment transaction lifecycle."""
import re

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from ..const import (
    TJ_AUTHORIZED_STATUSES,
    TJ_CANCELED_STATUSES,
    TJ_FAILED_STATUSES,
    TJ_SUCCESS_STATUSES,
    TJ_STATUS_AUTHORIZED,
    TJ_STATUS_CANCELED,
    TJ_STATUS_FAILED,
    TJ_STATUS_PENDING,
    TJ_STATUS_SETTLED,
)


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    # === HOSTED PAYMENT SESSION (TJ eCommerce gateway) === #

    def _get_specific_rendering_values(self, processing_values):
        """Return the TJ hosted payment page redirect values for this transaction."""
        if self.provider_code != "tj":
            return super()._get_specific_rendering_values(processing_values)
        if self.operation != "online_redirect":
            return super()._get_specific_rendering_values(processing_values)
        redirect_url = self._tj_create_session()
        return {"api_url": redirect_url, "http_method": "get", "url_params": {}}

    def _tj_create_session(self):
        """Create a Transaction Junction hosted payment session and return its redirect URL."""
        self.ensure_one()
        provider = self.provider_id
        base_url = str(self.env["ir.config_parameter"].sudo().get_str("web.base.url") or "http://localhost:8070")
        merchant_ref = self._tj_merchant_ref()
        return_url = f"{base_url}/payment/tj/return?merchant_ref={merchant_ref}&tx_ref={self.id}&result=%s"
        success_url = return_url % "success"
        failed_url = return_url % "failed"
        cancel_url = return_url % "cancelled"
        payload = {
            "redirectSuccessUrl": success_url,
            "redirectFailedUrl": failed_url,
            "redirectCancelUrl": cancel_url,
            "paymentMethod": "ALL",
            "transaction": {
                "amount": float(self.amount or 0.0),
                "paymentMethods": ["ALL"],
                "merchantRef": merchant_ref,
            },
        }
        response = provider._send_api_request("POST", "ipgw/gateway/v1/sessions", json=payload)
        redirect_url = response.get("redirectUrl")
        if not redirect_url:
            raise ValidationError("Transaction Junction did not return a hosted payment page URL.")
        self.provider_reference = response.get("transactionId")
        return redirect_url

    def _tj_merchant_ref(self):
        """Build a customer-facing TJ merchant reference (max 25 chars)."""
        raw = re.sub(r"[^A-Z0-9]", "", (self.reference or "").upper())
        return f"VJ{raw}"[:25]

    # === WEBHOOK / NOTIFICATION HANDLING === #

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        if provider_code == "tj":
            return payment_data.get("merchantRef") or payment_data.get("transactionId")
        return super()._extract_reference(provider_code, payment_data)

    def _apply_updates(self, payment_data):
        if self.provider_code != "tj":
            return super()._apply_updates(payment_data)
        status = payment_data.get("transactionStatus")
        # The transaction lookup returns `transactionStatus` as an object with a
        # `name`; webhooks and the authorisation response return the string.
        if isinstance(status, dict):
            status = status.get("name")
        status = str(status or "")
        if status in TJ_SUCCESS_STATUSES:
            self.provider_reference = payment_data.get("transactionId") or self.provider_reference
            self._set_done()
        elif status in TJ_AUTHORIZED_STATUSES:
            self.provider_reference = payment_data.get("transactionId") or self.provider_reference
            self._set_authorized()
        elif status in TJ_CANCELED_STATUSES:
            self.provider_reference = payment_data.get("transactionId") or self.provider_reference
            self._set_canceled()
        elif status in TJ_FAILED_STATUSES:
            self.provider_reference = payment_data.get("transactionId") or self.provider_reference
            self._set_error(
                self.env._("The Transaction Junction payment could not be completed (status %s).", status)
            )
        else:
            self._set_error(
                self.env._("The Transaction Junction payment status '%s' is not supported yet.", status)
            )

    def _extract_amount_data(self, payment_data):
        if self.provider_code != "tj":
            return super()._extract_amount_data(payment_data)
        amount = payment_data.get("amount")
        if amount is None:
            return None
        return {"amount": float(amount), "currency_code": "ZAR"}
