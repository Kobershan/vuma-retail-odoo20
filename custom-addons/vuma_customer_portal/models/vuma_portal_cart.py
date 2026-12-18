# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class VumaPortalCart(models.Model):
    """Shopping cart of a portal customer; may hold lines from several companies."""

    _name = "vuma.portal.cart"
    _description = "Vuma Customer Portal Cart"
    _order = "id desc"

    partner_id = fields.Many2one(
        string="Customer", comodel_name="res.partner", required=True, index=True
    )
    company_id = fields.Many2one(
        string="Company",
        comodel_name="res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        string="Currency", related="company_id.currency_id", readonly=True
    )
    state = fields.Selection(
        string="State",
        selection=[
            ("active", "Active"),
            ("completed", "Completed"),
            ("canceled", "Canceled"),
        ],
        default="active",
        required=True,
    )
    line_ids = fields.One2many(
        string="Lines", comodel_name="vuma.portal.cart.line", inverse_name="cart_id"
    )

    @api.model_create_multi
    def create(self, vals_list):
        carts = super().create(vals_list)
        for cart in carts:
            if not cart.partner_id and self.env.user.partner_id:
                cart.partner_id = self.env.user.partner_id
        return carts

    # === CREDIT === #

    def _check_credit_limit(self, amount):
        """Refuse a basket that would push the customer past their credit limit.

        Same rule the sales desk applies when an order is confirmed: the group
        limit when one is configured, otherwise the partner's own limit,
        measured against the account's current exposure.
        """
        partner = self.partner_id.commercial_partner_id or self.partner_id
        limit = (
            getattr(partner, "vuma_group_credit_limit", 0.0)
            or getattr(partner, "credit_limit", 0.0)
            or 0.0
        )
        if not limit:
            return
        exposure = getattr(partner, "vuma_group_exposure", 0.0) or 0.0
        if exposure + amount > limit:
            raise UserError(_(
                "This order of %(amount).2f would take your account to %(exposure).2f "
                "outstanding, above your credit limit of %(limit).2f. Pay some of your "
                "open invoices first, or contact us to raise your limit.",
                amount=amount,
                exposure=exposure,
                limit=limit,
            ))

    # === CHECKOUT === #

    def action_checkout(self):
        """Turn the mixed-company cart into one sales order per source company.

        Returns the confirmed sale orders as a recordset.
        """
        self.ensure_one()
        if self.state != "active":
            raise UserError(_("The cart is no longer active."))
        if not self.line_ids:
            raise UserError(_("Your cart is empty."))

        total = sum(self.line_ids.mapped("amount_subtotal"))
        self._check_credit_limit(total)

        partner = self.partner_id.commercial_partner_id or self.partner_id
        order_ids = []
        for company in self.line_ids.mapped("company_id").sorted("name"):
            lines = self.line_ids.filtered(lambda l: l.company_id == company)
            lines = lines.sorted(lambda l: (l.product_id.name, l.id)).filtered(
                lambda l: l.quantity > 0
            )
            if not lines:
                continue
            order = self.env["sale.order"].sudo().create({
                "partner_id": partner.id,
                "company_id": company.id,
                "date_order": fields.Datetime.now(),
                # Portal orders are always single-company: never inherit the
                # admin default that would auto-split them on confirm.
                "vuma_is_mixed_basket": False,
            })
            for line in lines:
                self.env["sale.order.line"].sudo().create({
                    "order_id": order.id,
                    "product_id": line.product_id.id,
                    "company_id": company.id,
                    "vuma_source_company_id": company.id,
                    "product_uom_qty": line.quantity,
                    "price_unit": line.price_unit,
                })
            order.action_confirm()
            order_ids.append(order.id)

        if not order_ids:
            raise UserError(_("The cart has no orderable lines."))

        self.write({"state": "completed", "line_ids": [(6, 0, [])]})
        return self.env["sale.order"].browse(order_ids)
