# -*- coding: utf-8 -*-
"""Transaction Junction hosted-payment webhook and return controllers."""

import odoo
from odoo import http
from odoo.http import request
from odoo.tools.translate import LazyTranslate

from odoo.addons.payment.logging import get_payment_logger

_logger = get_payment_logger(__name__)
_lt = LazyTranslate(__name__)

# Transaction Junction statuses a *return URL* may report. They are never
# trusted on their own: the handler always re-reads the transaction from the
# gateway when a gateway reference is known.
_RETURN_FALLBACK_STATUS = {
    "success": "PAYMENT_SETTLED",
    "cancelled": "PAYMENT_CANCELLED",
    "canceled": "PAYMENT_CANCELLED",
    "failed": "PAYMENT_FAILED",
}


class TransactionJunctionController(http.Controller):
    """Hosted Payment Page webhook + return handling for the TJ gateway."""

    @http.route(
        "/payment/tj/webhook",
        type="json2",
        auth="public",
        methods=["POST"],
        csrf=False,
    )
    def payment_tj_webhook(self, **kwargs):
        """Receive the Transaction Junction hosted payment page webhook.

        ``type="json2"`` hands us the raw JSON body as keyword arguments: TJ
        posts a plain object, not a JSON-RPC envelope. The status is then
        verified against the gateway transaction lookup rather than taken from
        the payload.
        """
        payload = kwargs or {}
        _logger.info("TJ webhook received: %s", payload)
        transaction_id = str(payload.get("transactionId") or "")
        payment = self._find_payment(
            merchant_ref=str(payload.get("merchantRef") or ""),
            transaction_id=transaction_id,
        )
        if not payment:
            # Unknown transaction: nothing to update locally; TJ retries webhooks.
            return {"status": "ignored"}
        gateway_id = self._gateway_transaction_id(payment) or transaction_id
        if not gateway_id:
            return {"status": "error", "message": "Missing transactionId"}
        response = payment.provider_id._send_api_request(
            "GET", f"ipgw/gateway/v1/transactions/{gateway_id}"
        )
        state = self._apply_response(payment, response)
        return {"status": state, "transactionId": gateway_id}

    @http.route(
        "/payment/tj/return",
        type="http",
        auth="public",
        methods=["GET"],
        website=True,
        sitemap=False,
    )
    def payment_tj_return(self, **kwargs):
        """Handle the customer coming back from the Transaction Junction page."""
        merchant_ref = str(kwargs.get("merchant_ref") or "")
        transaction_id = str(kwargs.get("transaction_id") or "")
        result = self._return_result(kwargs)
        _logger.info(
            "TJ return callback: merchant_ref=%s transaction_id=%s result=%s params=%s",
            merchant_ref, transaction_id, result, kwargs,
        )
        payment = self._find_payment(
            merchant_ref=merchant_ref,
            payment_ref=str(kwargs.get("payment_ref") or ""),
            tx_ref=str(kwargs.get("tx_ref") or ""),
            transaction_id=transaction_id,
        )
        if not payment:
            return request.redirect("/my/invoices?error=unknown_payment")

        # Never take the status from the query string: re-read the transaction
        # from the gateway. Only when no gateway reference exists yet (the
        # session was created but never registered) do we fall back, and then
        # only to park the payment in its non-final state.
        gateway_id = self._gateway_transaction_id(payment) or (
            transaction_id if transaction_id.isdigit() else ""
        )
        if gateway_id:
            try:
                response = payment.provider_id._send_api_request(
                    "GET", f"ipgw/gateway/v1/transactions/{gateway_id}"
                )
                self._apply_response(payment, response)
            except Exception:  # noqa: BLE001 - a bad gateway answer must not 500
                _logger.exception("TJ return: transaction lookup failed for %s", gateway_id)
        else:
            _logger.warning(
                "TJ return for %s carries no gateway reference; leaving the payment "
                "for the webhook to settle.", payment.display_name if hasattr(payment, "display_name") else payment,
            )

        if payment.state == "done":
            return request.redirect("/my/invoices?paid=1")
        if payment.state in ("failed", "canceled", "error"):
            return request.redirect("/my/invoices?error=payment_not_completed")
        return request.redirect("/my/invoices?error=payment_pending")

    @http.route(
        "/tj/pay/<string:token>",
        type="http",
        auth="public",
        methods=["GET"],
        website=True,
        sitemap=False,
    )
    def payment_tj_pay_link(self, token):
        """Customer-facing hosted payment link: start (or resume) its payment."""
        Link = self.env["vuma.tj.payment.link"].sudo()
        cleaned = str(token or "").strip()
        link = Link.search([("token", "=", cleaned.lower())], limit=1)
        if not link:
            link = Link.search([("token", "=", cleaned)], limit=1)
        if not link:
            return request.redirect("/my/invoices?error=unknown_link")
        if link.state == "done":
            return request.redirect("/my/invoices?error=already_paid")
        if link.state in ("canceled", "expired"):
            return request.redirect("/my/invoices?error=link_unavailable")
        if link._is_expired():
            link.state = "expired"
            return request.redirect("/my/invoices?error=link_expired")
        try:
            redirect_url = link.action_create_payment()
        except Exception:  # noqa: BLE001 - the customer gets a page, not a traceback
            _logger.exception("Could not start the payment of link %s", link.id)
            return request.redirect("/my/invoices?error=payment_unavailable")
        if not redirect_url:
            return request.redirect("/my/invoices?error=payment_unavailable")
        # `local=False`: the hosted payment page lives on another domain, and
        # the default redirect would strip its scheme and host.
        return request.redirect(redirect_url, local=False)

    # === HELPERS === #

    @staticmethod
    def _return_result(kwargs):
        """Normalise the return query string into success / cancelled / failed."""
        raw = str(kwargs.get("result") or kwargs.get("status") or "").lower()
        if not raw:
            flag = str(kwargs.get("success") or "").strip().lower()
            raw = "success" if flag in ("true", "1", "yes") else (
                "failed" if flag in ("false", "0", "no") else ""
            )
        if raw in _RETURN_FALLBACK_STATUS:
            return "success" if raw == "success" else raw
        # A raw Transaction Junction status was passed instead of a result.
        if raw.upper().startswith("PAYMENT_") or raw.upper().startswith("3DS_"):
            if raw.upper() in ("PAYMENT_SETTLED", "PAYMENT_AUTHORISED", "3DS_AUTHORISED"):
                return "success"
            if raw.upper() in ("PAYMENT_CANCELLED",):
                return "cancelled"
            return "failed"
        return raw or "success"

    @staticmethod
    def _gateway_transaction_id(payment):
        """The gateway reference this local record knows, if any."""
        if payment._name == "payment.transaction":
            return str(payment.provider_reference or "")
        return str(payment.tj_transaction_id or "")

    @staticmethod
    def _apply_response(payment, response):
        """Push a verified gateway response onto the local record and return its state."""
        if payment._name == "payment.transaction":
            payment._apply_updates(response)
        else:
            payment._apply_gateway_response(response)
        return payment.state

    def _find_payment(self, merchant_ref="", payment_ref="", tx_ref="", transaction_id=""):
        """Locate the local record a Transaction Junction callback refers to.

        Callbacks arrive unauthenticated (``auth="public"``), so every record is
        re-bound to the superuser: ``sudo()`` alone only lifts ACLs, it keeps the
        public user as ``env.user``, and posting a payment later asks that user
        for its companies.
        """
        def _system_model(name):
            return self.env[name].with_user(odoo.SUPERUSER_ID).sudo()

        if merchant_ref:
            payment = _system_model("vuma.tj.payment").search(
                [("merchant_ref", "=", merchant_ref)], limit=1
            )
            if payment:
                return payment
        if payment_ref and str(payment_ref).isdigit():
            payment = _system_model("vuma.tj.payment").browse(int(payment_ref))
            if payment.exists():
                return payment
        Transaction = _system_model("payment.transaction")
        if transaction_id and str(transaction_id).isdigit():
            # The gateway's own id, as recorded when the session was created.
            tx = Transaction.search(
                [("provider_code", "=", "tj"), ("provider_reference", "=", str(transaction_id))],
                limit=1,
            )
            if tx:
                return tx
        if tx_ref and str(tx_ref).isdigit():
            tx = Transaction.browse(int(tx_ref))
            if tx.exists() and tx.provider_code == "tj":
                return tx
        return None
