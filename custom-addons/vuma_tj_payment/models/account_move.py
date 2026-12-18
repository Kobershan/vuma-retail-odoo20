# -*- coding: utf-8 -*-
"""Customer invoice actions for Transaction Junction payment links."""

from odoo import _, models
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    def action_tj_payment_link(self):
        """Create (or reuse) a hosted payment link that settles this invoice.

        Staff use this from a customer invoice to send the customer a URL they
        can pay by card, without needing a seat in the backend cart.
        """
        self.ensure_one()
        if self.move_type != "out_invoice":
            raise ValidationError(_("Only a customer invoice can be paid with a link."))
        if self.state != "posted":
            raise ValidationError(_("Post the invoice before creating a payment link."))
        if self.amount_residual <= 0:
            raise ValidationError(_("This invoice is already fully paid."))

        # Reuse an unused link rather than minting a new URL on every click.
        link = self.env["vuma.tj.payment.link"].search([
            ("invoice_ids", "in", self.ids),
            ("state", "=", "draft"),
        ], order="id desc", limit=1)
        if link and link._is_expired():
            link.state = "expired"
            link = self.env["vuma.tj.payment.link"]
        if not link:
            link = self.env["vuma.tj.payment.link"].action_generate(self)

        return {
            "type": "ir.actions.act_window",
            "name": _("Payment Link"),
            "res_model": "vuma.tj.payment.link",
            "res_id": link.id,
            "view_mode": "form",
            "target": "new",
        }
