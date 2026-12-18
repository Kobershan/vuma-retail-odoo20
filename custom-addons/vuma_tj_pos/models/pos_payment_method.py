# -*- coding: utf-8 -*-
"""Transaction Junction card payments at the point of sale.

The Junction@POS service sits next to the till and exposes ``POST /card``.
Unlike the hosted payment page used by the customer portal, its amounts are
given in **minor units** (cents for ZAR), so this model is the single place
that converts the amount, talks to the terminal and interprets
``response_code == "00"`` as an approval.
"""
import json
import logging
import re
import uuid

import requests

from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied, UserError

_logger = logging.getLogger(__name__)


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    #: Where the Junction@POS service listens when it runs on the till itself.
    TJ_TERMINAL_URL = "http://localhost:20001/tjpos/v1"
    #: A card sale waits for the customer to insert a card and a PIN.
    TJ_TIMEOUT = 60

    tj_terminal_url = fields.Char(
        string="Terminal URL",
        default=TJ_TERMINAL_URL,
        copy=False,
        help="Base URL of the Junction@POS service, for example "
             "http://localhost:20001/tjpos/v1. Point it at the machine that "
             "runs the Transaction Junction app when it is not Odoo itself.",
    )
    tj_latest_response = fields.Char(
        string="Last terminal response",
        copy=False,
        groups="point_of_sale.group_pos_manager",
    )

    # ------------------------------------------------------------------
    # Terminal provider registration
    # ------------------------------------------------------------------
    def _get_terminal_provider_selection(self):
        return super()._get_terminal_provider_selection() + [
            ("tj", "Transaction Junction"),
        ]

    @api.model
    def get_payment_providers(self):
        return super().get_payment_providers() + [
            {
                "type": "terminal",
                "provider": "tj",
                "module": "vuma_tj_pos",
                "name": "Transaction Junction",
            },
        ]

    # ------------------------------------------------------------------
    # Card sale
    # ------------------------------------------------------------------
    @api.model
    def tj_card_payment(self, payment_method_id, amount, reference=""):
        """Run one card sale on the terminal and describe the outcome.

        Called by the PoS client from ``PaymentInterface.sendPaymentRequest``,
        which waits for this answer before marking the payment line done or
        offering a retry.

        :param int payment_method_id: the ``pos.payment.method`` in use.
        :param float amount: amount in the payment method's currency.
        :param str reference: caller supplied reference (the payment line uuid).
        :returns: ``approved``, ``response_code``, ``message``,
                  ``transaction_ref``, ``approval_code``, ``amount_cents`` and
                  ``merchant_ref``.
        """
        if not self.env.su and not self.env.user.has_group(
            "point_of_sale.group_pos_user"
        ):
            raise AccessDenied()

        method = self.sudo().browse(int(payment_method_id))
        if method.payment_provider != "tj":
            raise UserError(
                _("This payment method is not a Transaction Junction terminal.")
            )

        currency = method.company_id.currency_id or self.env.company.currency_id
        if not currency:
            raise UserError(
                _("No currency is configured for %s.", method.company_id.display_name)
            )

        # Junction@POS takes minor units: 12.34 ZAR is sent as 1234.
        amount_cents = int(round(float(amount) * (10 ** (currency.decimal_places or 2))))
        if amount_cents <= 0:
            raise UserError(_("A card payment must be greater than zero."))

        merchant_ref = self._tj_pos_merchant_ref(reference)
        url = method._tj_pos_endpoint()
        payload = method._tj_pos_payload(amount_cents, currency, merchant_ref, reference)

        try:
            response = method._tj_pos_request(url, payload)
        except requests.exceptions.RequestException as exc:
            # A terminal that is off or unplugged must not break the sale:
            # the cashier gets a message and can retry or take cash.
            _logger.warning("TJ POS call to %s failed: %s", url, exc)
            return method._tj_pos_result(
                False,
                "",
                _("The terminal could not be reached: %s") % exc,
                amount_cents=amount_cents,
                merchant_ref=merchant_ref,
            )

        try:
            data = response.json()
        except (ValueError, AttributeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        method.sudo().write({"tj_latest_response": json.dumps(data, default=str)[:4096]})

        code = str(data.get("response_code") or data.get("responseCode") or "").strip()
        status_code = getattr(response, "status_code", 0) or 0
        approved = bool(200 <= status_code < 300 and code == "00")
        message = str(
            data.get("message")
            or data.get("response_message")
            or data.get("responseMessage")
            or ""
        )
        if not approved and not message:
            message = (
                _("The terminal answered with HTTP %s.") % status_code
                if not 200 <= status_code < 300
                else _("The card payment was declined (code %s).") % (code or "-")
            )

        result = method._tj_pos_result(
            approved,
            code,
            message,
            amount_cents=amount_cents,
            merchant_ref=merchant_ref,
        )
        result.update(
            {
                "transaction_ref": str(
                    data.get("transaction_id")
                    or data.get("transactionId")
                    or data.get("rrn")
                    or ""
                ),
                "approval_code": str(
                    data.get("approval_code")
                    or data.get("approvalCode")
                    or data.get("auth_code")
                    or ""
                ),
            }
        )
        _logger.info(
            "TJ POS %s on %s -> %s (%s)",
            merchant_ref,
            url,
            "APPROVED" if approved else "REFUSED",
            code or status_code,
        )
        return result

    # ------------------------------------------------------------------
    # Helpers (kept separate so the request itself can be stubbed)
    # ------------------------------------------------------------------
    def _tj_pos_endpoint(self):
        """Full URL of the card endpoint of this terminal."""
        self.ensure_one()
        base = (self.tj_terminal_url or self.TJ_TERMINAL_URL).strip()
        return f"{base.rstrip('/')}/card"

    @api.model
    def _tj_pos_payload(self, amount_cents, currency, merchant_ref, reference):
        """Body sent to ``POST /card`` (amount already in minor units)."""
        return {
            "amount": amount_cents,
            "currency": currency.name,
            "merchantRef": merchant_ref,
            "orderId": reference or "",
            "paymentMethod": "card",
        }

    def _tj_pos_request(self, url, payload):
        """POST the sale to the Junction@POS service."""
        self.ensure_one()
        return requests.post(url, json=payload, timeout=self.TJ_TIMEOUT)

    @api.model
    def _tj_pos_merchant_ref(self, reference):
        """Alphanumeric reference of at most 25 characters, ``VJ`` prefixed."""
        cleaned = re.sub(r"[^A-Za-z0-9]", "", str(reference or "")).upper()[:23]
        return f"VJ{cleaned}" if cleaned else f"VJ{uuid.uuid4().hex[:8].upper()}"

    @api.model
    def _tj_pos_result(
        self, approved, response_code, message, amount_cents=0, merchant_ref=""
    ):
        return {
            "approved": bool(approved),
            "response_code": response_code or "",
            "message": str(message or ""),
            "amount_cents": amount_cents,
            "merchant_ref": merchant_ref,
        }
