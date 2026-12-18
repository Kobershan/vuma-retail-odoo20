# -*- coding: utf-8 -*-
"""Transaction Junction payment links for customer-facing pay-later flows."""

import uuid
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class VumaTJPaymentLink(models.Model):
    """An expirable, customer-facing hosted payment link."""

    _name = "vuma.tj.payment.link"
    _description = "Transaction Junction Payment Link"
    _order = "id desc"
    _rec_name = "description"

    token = fields.Char(
        string="Token",
        required=True,
        index=True,
        copy=False,
        default=lambda self: uuid.uuid4().hex,
        help="Public token used in the pay URL /tj/pay/<token>.",
    )
    pay_url = fields.Char(string="Pay Link", compute="_compute_pay_url")
    partner_id = fields.Many2one(
        string="Customer", comodel_name="res.partner", required=True, index=True
    )
    company_id = fields.Many2one(
        string="Company", comodel_name="res.company", required=True,
        help="Company the payment is booked against.",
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
        string="Amount", currency_field="currency_id", required=True,
        help="Amount the customer agreed to pay.",
    )
    description = fields.Char(string="Description", required=False)
    invoice_ids = fields.Many2many(
        string="Invoices",
        comodel_name="account.move",
        relation="vuma_tj_payment_link_invoice_rel",
        column1="link_id",
        column2="invoice_id",
        domain=[("move_type", "=", "out_invoice")],
        help="Invoices this link settles; the card charge is allocated across them.",
    )
    state = fields.Selection(
        string="Status",
        selection=[
            ("draft", "Draft"),
            ("pending", "Pending"),
            ("done", "Paid"),
            ("canceled", "Canceled"),
            ("expired", "Expired"),
        ],
        default="draft",
        required=True,
    )
    payment_id = fields.Many2one(
        string="Payment", comodel_name="vuma.tj.payment", ondelete="set null", copy=False
    )
    expires_at = fields.Datetime(string="Expires At")
    used_at = fields.Datetime(string="Used At", copy=False)

    # === LIFECYCLE === #

    @api.model
    def _normalize_token(self, token):
        return str(token or uuid.uuid4().hex).strip().lower()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["token"] = self._normalize_token(vals.get("token"))
        return super().create(vals_list)

    def _is_expired(self):
        self.ensure_one()
        return bool(self.expires_at and self.expires_at <= fields.Datetime.now())

    def _compute_pay_url(self):
        base = str(self.env["ir.config_parameter"].sudo().get_str("web.base.url") or "").rstrip("/")
        for link in self:
            link.pay_url = f"{base}/tj/pay/{link.token}" if base and link.token else ""

    @api.model
    def action_generate(self, invoices, validity_days=7):
        """Build a payment link that settles the given open customer invoices.

        :param invoices: posted ``out_invoice`` records with a residual amount
        :param validity_days: how long the link stays usable
        :return: the created :model:`vuma.tj.payment.link`
        """
        invoices = invoices.exists().filtered(
            lambda inv: inv.move_type == "out_invoice" and inv.state == "posted"
        )
        if not invoices:
            raise ValidationError(_("A payment link needs at least one posted customer invoice."))
        amount = sum(invoices.mapped("amount_residual"))
        if amount <= 0:
            raise ValidationError(_("Those invoices are already fully paid."))
        currencies = invoices.mapped("currency_id")
        if len(currencies) != 1:
            raise ValidationError(_("A payment link cannot span several currencies."))
        partner = invoices.commercial_partner_id
        if len(partner) != 1:
            raise ValidationError(_("A payment link must belong to a single customer."))

        # One card charge settles every invoice, but it is booked against a
        # single company: pick the one carrying most of the money. The
        # allocation itself follows each invoice's own company.
        per_company = {}
        for invoice in invoices:
            per_company[invoice.company_id] = (
                per_company.get(invoice.company_id, 0.0) + invoice.amount_residual
            )
        company = max(per_company, key=per_company.get)

        provider = self.env["payment.provider"].sudo().search(
            [("code", "=", "tj")], order="is_published desc, id", limit=1
        )
        if not provider:
            raise ValidationError(_("The Transaction Junction provider is not configured."))

        return self.sudo().create({
            "partner_id": partner.id,
            "company_id": company.id,
            "provider_id": provider.id,
            "currency_id": currencies.id,
            "amount": amount,
            "description": ", ".join(invoices.mapped("name"))[:250],
            "invoice_ids": [fields.Command.set(invoices.ids)],
            "expires_at": fields.Datetime.now() + _timedelta_days(validity_days),
        })

    def action_cancel(self):
        for link in self:
            if link.state == "done":
                raise ValidationError(_("A paid payment link cannot be canceled."))
            link.state = "canceled"

    def action_regenerate_token(self):
        """Invalidate the current URL and issue a fresh one."""
        for link in self:
            link.write({"token": self._normalize_token(None)})

    # === PAYMENT === #

    def action_create_payment(self):
        """Start (or resume) the Transaction Junction charge for this link.

        :return: the hosted payment page URL the customer is sent to
        """
        self.ensure_one()
        if self.state == "done":
            raise ValidationError(_("This payment link has already been paid."))
        if self.state in ("canceled", "expired"):
            raise ValidationError(_("This payment link is no longer available."))
        if not self.invoice_ids:
            raise ValidationError(_("A payment link must reference at least one invoice."))
        if self._is_expired():
            self.state = "expired"
            raise ValidationError(_("This payment link has expired."))

        payment = self.payment_id
        if not payment or payment.state in ("done", "failed", "canceled"):
            payment = self.env["vuma.tj.payment"].sudo().create({
                "name": self.token,
                "partner_id": self.partner_id.id,
                "company_id": self.company_id.id,
                "provider_id": self.provider_id.id,
                "currency_id": self.currency_id.id,
                "amount": self.amount,
                "invoice_ids": [fields.Command.set(self.invoice_ids.ids)],
            })
            self.payment_id = payment.id

        redirect_url = payment.action_start_payment()
        self.write({"state": "pending", "used_at": fields.Datetime.now()})
        return redirect_url

    @api.model
    def _mark_paid(self, payment):
        """Flag the links this payment settled as paid."""
        if not payment:
            return
        links = self.sudo().search([("payment_id", "=", payment.id), ("state", "!=", "done")])
        if links:
            links.write({"state": "done"})


def _timedelta_days(days):
    """A timedelta of ``days`` days (0 or False means no expiry)."""
    return timedelta(days=days or 0)
