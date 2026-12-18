# -*- coding: utf-8 -*-
"""Cross-company Transaction Junction customer payments."""
import json
import re
import uuid

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from ..const import (
    TJ_AUTHORIZED_STATUSES,
    TJ_CANCELED_STATUSES,
    TJ_FAILED_STATUSES,
    TJ_SUCCESS_STATUSES,
)


class VumaTJPayment(models.Model):
    """A single TJ card charge that may settle invoices across companies."""

    _name = "vuma.tj.payment"
    _description = "Transaction Junction Payment"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Reference", required=True, default="TJ Payment")
    partner_id = fields.Many2one(
        string="Customer", comodel_name="res.partner", required=True, index=True,
        help="Commercial partner the payment settles.",
    )
    company_id = fields.Many2one(
        string="Company", comodel_name="res.company", required=True, help="Company the payment is booked against.",
    )
    provider_id = fields.Many2one(
        string="Provider", comodel_name="payment.provider", required=True, index=True,
        domain=[("code", "=", "tj")],
    )
    currency_id = fields.Many2one(
        string="Currency", comodel_name="res.currency", required=True,
        default=lambda self: self.env.company.currency_id,
    )
    amount = fields.Monetary(
        string="Amount", currency_field="currency_id", required=True, help="Amount charged by the card.",
    )
    state = fields.Selection(
        string="Status",
        selection=[
            ("draft", "Draft"),
            ("pending", "Pending"),
            ("authorized", "Authorized"),
            ("done", "Confirmed"),
            ("failed", "Failed"),
            ("canceled", "Canceled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )
    invoice_ids = fields.Many2many(
        string="Invoices",
        comodel_name="account.move",
        relation="vuma_tj_payment_invoice_rel",
        column1="payment_id",
        column2="invoice_id",
        required=True,
        domain=[
            ("move_type", "in", ("out_invoice", "out_refund")),
            ("state", "not in", ("cancel",)),
        ],
    )
    sale_order_ids = fields.Many2many(
        string="Sales Orders",
        comodel_name="sale.order",
        relation="vuma_tj_payment_sale_order_rel",
        column1="payment_id",
        column2="id",
        required=False,
    )
    merchant_ref = fields.Char(
        string="Merchant Ref", required=True, index=True,
        help="Transaction Junction merchant reference (max 25 characters).",
    )
    tj_transaction_id = fields.Char(string="TJ Transaction ID", copy=False)
    tj_session_id = fields.Char(string="TJ Session ID", copy=False)
    tj_status = fields.Char(string="TJ Status", copy=False)
    tj_amount = fields.Monetary(string="TJ Amount", currency_field="currency_id", copy=False)
    tj_response = fields.Text(string="TJ Response", copy=False)
    webhook_data = fields.Text(string="Webhook Data", copy=False)
    failure_reason = fields.Text(string="Failure Reason", copy=False)
    paid_at = fields.Datetime(string="Paid At", copy=False)

    line_ids = fields.One2many(
        string="Allocations", comodel_name="vuma.tj.payment.line", inverse_name="payment_id", required=False
    )

    @api.model_create_multi
    def create(self, vals_list):
        # `merchant_ref` is required, so it has to exist before the INSERT;
        # filling it afterwards (as a post-create fixup) would violate NOT NULL.
        for vals in vals_list:
            ref = str(vals.get("merchant_ref") or "").strip()
            if not ref or ref == "New":
                vals["merchant_ref"] = self._build_merchant_ref_from(vals.get("name"))
        return super().create(vals_list)

    @api.model
    def _build_merchant_ref_from(self, name, exclude_ids=()):
        """A unique alphanumeric merchant reference, at most 25 characters.

        Transaction Junction rejects anything longer than 25 characters and
        stores it verbatim, so every reference is namespaced with ``VJ`` and
        made unique within this database to keep webhook lookups unambiguous.
        """
        raw = re.sub(r"[^A-Z0-9]", "", str(name or "").upper()) or "PAYMENT"
        candidate = f"VJ{raw}"[:25]
        for _attempt in range(25):
            domain = [("merchant_ref", "=", candidate)]
            if exclude_ids:
                domain.append(("id", "not in", list(exclude_ids)))
            if not self.sudo().search(domain, limit=1):
                return candidate
            candidate = f"VJ{raw[:17]}{uuid.uuid4().hex[:6].upper()}"[:25]
        # Vanishingly unlikely: hand back a fresh reference rather than fail.
        return f"VJ{uuid.uuid4().hex[:23].upper()}"[:25]

    @api.constrains("merchant_ref")
    def _check_merchant_ref_length(self):
        """Transaction Junction refuses references longer than 25 characters."""
        for payment in self:
            if not payment.merchant_ref or len(payment.merchant_ref) > 25:
                raise ValidationError(_(
                    "The merchant reference must be 1 to 25 characters, got '%s'.",
                    payment.merchant_ref or "",
                ))

    # === STATE === #

    def action_start_payment(self):
        """Create a Transaction Junction hosted payment session for this payment."""
        self.ensure_one()
        if self.state in ("done", "failed"):
            raise ValidationError("Only pending payments can be charged.")
        self.write({"state": "pending"})
        redirect_url = self._create_tj_session()
        return redirect_url

    def _build_merchant_ref(self):
        return self._build_merchant_ref_from(self.name, exclude_ids=self.ids)

    def _create_tj_session(self):
        """Create a TJ hosted payment session; returns the redirect URL."""
        self.ensure_one()
        base_url = str(
            self.env["ir.config_parameter"].sudo().get_str("web.base.url") or "http://localhost:8070"
        )
        merchant_ref = self.merchant_ref or self._build_merchant_ref()
        return_url = f"{base_url}/payment/tj/return?merchant_ref={merchant_ref}&payment_ref={self.id}&result=%s"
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
        response = self.provider_id._send_api_request("POST", "ipgw/gateway/v1/sessions", json=payload)
        self.tj_session_id = str(response.get("ipgwSId") or "")
        self.tj_transaction_id = str(response.get("transactionId") or "")
        self.tj_status = "PAYMENT_INITIATED"
        self.tj_amount = float(response.get("amount") or self.amount or 0.0)
        self.write({"state": "pending"})
        return response.get("redirectUrl")

    def _apply_gateway_response(self, response):
        """Apply a verified Transaction Junction gateway response to this payment."""
        self.ensure_one()
        raw_status = response.get("transactionStatus") or "PAYMENT_FAILED"
        # The transaction lookup returns `transactionStatus` as an object with a
        # `name`, while webhooks and the authorisation response return the plain
        # enum string. Accept both.
        if isinstance(raw_status, dict):
            raw_status = raw_status.get("name") or "PAYMENT_FAILED"
        status = str(raw_status)
        self.tj_transaction_id = str(response.get("transactionId") or self.tj_transaction_id or "")
        self.tj_status = status
        self.tj_amount = float(response.get("amount") or self.amount or 0.0)
        self.tj_response = json.dumps(response, default=str)
        self.webhook_data = json.dumps(response, default=str)

        if status in TJ_SUCCESS_STATUSES:
            self.state = "done"
            self.paid_at = fields.Datetime.now()
            self._post_successful_payment()
            self.env["vuma.tj.payment.link"]._mark_paid(self)
        elif status in TJ_AUTHORIZED_STATUSES:
            self.state = "authorized"
        elif status in TJ_CANCELED_STATUSES:
            self.state = "canceled"
        elif status in TJ_FAILED_STATUSES:
            self.state = "failed"
            self.failure_reason = json.dumps(response, default=str)
        else:
            self.state = "failed"
            self.failure_reason = f"Unsupported Transaction Junction status: {status}"
        return self

    # === RECONCILIATION === #

    def _select_journal(self, company):
        """The journal this company's share is booked into: cash first, then bank."""
        Journal = self.env["account.journal"].sudo()
        journal = Journal.search(
            [("company_id", "=", company.id), ("type", "=", "cash")], order="id asc", limit=1
        )
        if not journal:
            journal = Journal.search(
                [("company_id", "=", company.id), ("type", "=", "bank")], order="id asc", limit=1
            )
        return journal

    def _post_successful_payment(self):
        """Allocate the confirmed TJ amount across the selected invoices and post payments."""
        self.ensure_one()
        remaining = float(self.amount or 0.0)
        allocations = []
        companies = self.invoice_ids.mapped("company_id").exists()
        for company in companies:
            if remaining <= 0:
                break
            invoices = self.invoice_ids.filtered(
                lambda inv: inv.company_id == company and inv.payment_state in ("not_paid", "partial")
            ).sorted(lambda inv: (inv.due_date or inv.date, inv.id))
            for invoice in invoices:
                if remaining <= 0:
                    break
                residual = float(invoice.amount_residual or 0.0)
                if residual <= 0:
                    continue
                allocated = min(residual, remaining)
                remaining -= allocated
                allocations.append((company, invoice, allocated, invoice.currency_id.id))

        existing = self.line_ids
        if existing:
            existing.unlink()
        for company, invoice, allocated, currency_id in allocations:
            self.env["vuma.tj.payment.line"].create({
                "payment_id": self.id,
                "company_id": company.id,
                "invoice_id": invoice.id,
                "amount": allocated,
                "currency_id": currency_id,
            })

        by_company = {}
        for line in self.line_ids:
            by_company.setdefault(line.company_id, self.env["vuma.tj.payment.line"].browse())
            by_company[line.company_id] |= line

        for company, company_lines in by_company.items():
            company = company.sudo()
            invoices = self.env["account.move"].sudo().browse(
                [line.invoice_id.id for line in company_lines if line.invoice_id]
            )
            if not invoices:
                continue
            allocated_total = sum(company_lines.mapped("amount"))
            journal = self._select_journal(company)
            if not journal:
                raise ValidationError(
                    f"No cash or bank journal is configured for {company.display_name}, so this "
                    "Transaction Junction payment cannot be allocated."
                )
            method_line = journal.sudo().inbound_payment_method_line_ids.filtered(
                lambda l: l.payment_provider_id == self.provider_id
            )[:1] or journal.sudo().inbound_payment_method_line_ids[:1]
            Register = self.env["account.payment.register"].sudo().with_company(company).with_context(
                active_model="account.move",
                active_ids=invoices.ids,
                vuma_mixed_basket=True,
            )
            wizard = Register.create({
                "amount": allocated_total,
                "payment_date": fields.Datetime.now(),
                "journal_id": journal.id,
                "payment_method_line_id": method_line.id if method_line else False,
                # One payment per collected amount, allocated to the oldest
                # invoices first (mirrors the mixed-basket collection logic).
                "group_payment": True,
            })
            wizard.group_payment = True
            if not wizard.can_edit_wizard:
                raise ValidationError(
                    "The invoices picked on this Transaction Junction payment do not share one "
                    "payment setup (for example mixed currencies), so the collected amount cannot be "
                    "allocated across them safely."
                )
            payments = wizard._create_payments()
            for payment in payments:
                payment.message_post(body=f"Transaction Junction payment {self.merchant_ref} allocated.")
                for line in company_lines:
                    if line.invoice_id in payments.mapped("invoice_ids"):
                        line.write({"account_payment_id": payment.id})


class VumaTJPaymentLine(models.Model):
    """One allocation of a TJ payment amount against one invoice (per company)."""

    _name = "vuma.tj.payment.line"
    _description = "Transaction Junction Payment Allocation"

    payment_id = fields.Many2one(
        string="Payment", comodel_name="vuma.tj.payment", ondelete="cascade", required=True, index=True
    )
    company_id = fields.Many2one(
        string="Company", comodel_name="res.company", required=True, help="Company the allocation posts against."
    )
    invoice_id = fields.Many2one(
        string="Invoice", comodel_name="account.move", required=True, ondelete="cascade", index=True
    )
    amount = fields.Monetary(string="Amount", currency_field="currency_id", required=True)
    currency_id = fields.Many2one(string="Currency", comodel_name="res.currency", required=True)
    account_payment_id = fields.Many2one(
        string="Posted Payment",
        comodel_name="account.payment",
        readonly=True,
        copy=False,
        help="The account payment this allocation was settled with.",
    )
