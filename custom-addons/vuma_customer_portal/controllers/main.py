# -*- coding: utf-8 -*-
"""Vuma customer portal: shop, cart, checkout, orders and invoices."""

from urllib.parse import urlencode

from odoo import Command, http
from odoo.http import request
from odoo.exceptions import UserError
from odoo.tools.translate import LazyTranslate

from odoo.addons.payment.logging import get_payment_logger

_logger = get_payment_logger(__name__)
_lt = LazyTranslate(__name__)


class VumaCustomerPortalController(http.Controller):
    """Public-facing pages a logged-in customer uses to shop and pay."""

    # === SHOP === #

    @http.route("/my/shop", type="http", auth="user", website=True, sitemap=False)
    def portal_shop(self, **kw):
        products = self.env["product.product"].sudo().search(
            [("active", "=", True), ("type", "in", ["consu", "service"])],
            order="name",
        )
        return request.render("vuma_customer_portal.shop", {
            "products": products,
            "companies": self.env["res.company"].sudo().search([], order="name"),
        })

    @http.route(
        "/my/shop/product/<int:product_id>", type="http", auth="user", website=True, sitemap=False
    )
    def portal_shop_product(self, product_id, **kw):
        product = self.env["product.product"].sudo().browse(product_id)
        return request.render("vuma_customer_portal.shop_product", {
            "product": product,
            "companies": self.env["res.company"].sudo().search([], order="name"),
        })

    # === CART === #

    @http.route("/my/cart", type="http", auth="user", website=True, sitemap=False)
    def portal_cart(self, **kw):
        cart = self._get_cart()
        if not cart:
            return request.redirect("/my/shop")
        return request.render("vuma_customer_portal.cart", {
            "cart": cart,
            "lines": cart.line_ids,
            "subtotal": sum(cart.line_ids.mapped("amount_subtotal")),
            "error": kw.get("error"),
        })

    @http.route(
        "/my/cart/add", type="http", auth="user", website=True, methods=["POST"], sitemap=False
    )
    def portal_cart_add(self, product_id=None, quantity=1, company_id=None, **kw):
        if not product_id:
            raise UserError(_lt("Please choose a product to add to your cart."))
        product = self.env["product.product"].sudo().browse(int(product_id))
        if not product.exists():
            raise UserError(_lt("This product does not exist any more."))
        cart = self._get_cart()
        if not cart:
            cart = self.env["vuma.portal.cart"].sudo().create({
                "partner_id": self.env.user.partner_id.id,
                "state": "active",
            })
        self.env["vuma.portal.cart.line"].sudo().create({
            "cart_id": cart.id,
            "product_id": product.id,
            "quantity": float(quantity or 1.0),
            "company_id": int(company_id) if company_id else product.company_id.id or self.env.user.company_id.id,
        })
        return request.redirect("/my/cart")

    @http.route(
        "/my/cart/remove", type="http", auth="user", website=True, methods=["POST"], sitemap=False
    )
    def portal_cart_remove(self, line_id=None, **kw):
        cart = self._get_cart()
        if cart and line_id:
            line = self.env["vuma.portal.cart.line"].sudo().browse(int(line_id))
            if line.exists() and line.cart_id == cart:
                line.unlink()
        return request.redirect("/my/cart")

    # === CHECKOUT === #

    @http.route(
        "/my/checkout", type="http", auth="user", website=True, methods=["POST"], sitemap=False
    )
    def portal_checkout(self, **kw):
        cart = self._get_cart()
        if not cart:
            return request.redirect("/my/shop")
        try:
            orders = cart.action_checkout()
        except UserError as exc:
            return self._redirect_error("/my/cart", exc)

        # The card charge settles invoices, so invoice whatever can be
        # invoiced straight away; the rest stays payable from /my/invoices.
        for order in orders:
            if order.invoice_status != "to invoice":
                continue
            try:
                order._create_invoices()
            except UserError as exc:
                _logger.info("Portal checkout: could not invoice %s: %s", order.name, exc)

        invoices = self.env["account.move"].sudo().search([
            ("invoice_origin", "in", orders.mapped("name")),
            ("move_type", "=", "out_invoice"),
            ("state", "=", "posted"),
        ])
        if not invoices:
            return request.redirect("/my/orders")
        try:
            redirect_url = self._create_payment(invoices)
        except UserError as exc:
            return self._redirect_error("/my/orders", exc)
        # `local=False`: the Transaction Junction payment page is off-site.
        return request.redirect(redirect_url, local=False)

    # === ORDERS === #

    @http.route("/my/orders", type="http", auth="user", website=True, sitemap=False)
    def portal_orders(self, **kw):
        orders = self.env["sale.order"].sudo().search([
            ("partner_id", "in", self.env.user.partner_id.ids + self.env.user.partner_id.commercial_partner_id.ids),
        ], limit=50)
        return request.render("vuma_customer_portal.orders", {
            "orders": orders,
            "error": kw.get("error"),
        })

    @http.route("/my/orders/<int:order_id>", type="http", auth="user", website=True, sitemap=False)
    def portal_order(self, order_id, **kw):
        order = self.env["sale.order"].sudo().browse(order_id)
        return request.render("vuma_customer_portal.order", {
            "order": order,
            "lines": order.order_line,
        })

    # === INVOICES / PAY === #

    @http.route("/my/invoices", type="http", auth="user", website=True, sitemap=False)
    def portal_invoices(self, **kw):
        partner = self.env.user.partner_id
        invoices = self.env["account.move"].sudo().search([
            ("partner_id", "in", partner.ids + partner.commercial_partner_id.ids),
            ("move_type", "=", "out_invoice"),
            ("state", "=", "posted"),
        ], limit=50)
        return request.render("vuma_customer_portal.invoices", {
            "invoices": invoices,
            "error": kw.get("error"),
            "paid": str(kw.get("paid") or "") in ("1", "true", "True"),
        })

    @http.route(
        "/my/invoices/<int:invoice_id>/pay",
        type="http",
        auth="user",
        website=True,
        methods=["GET", "POST"],
        sitemap=False,
    )
    def portal_invoice_pay(self, invoice_id, **kw):
        invoice = self.env["account.move"].sudo().browse(invoice_id)
        if not invoice.exists() or invoice.partner_id not in (
            self.env.user.partner_id | self.env.user.partner_id.commercial_partner_id
        ):
            return self._redirect_error("/my/invoices", _lt("That invoice is not on your account."))
        if invoice.amount_residual <= 0:
            return self._redirect_error("/my/invoices", _lt("That invoice is already fully paid."))
        try:
            redirect_url = self._create_payment(invoice)
        except UserError as exc:
            return self._redirect_error("/my/invoices", exc)
        # `local=False`: the Transaction Junction payment page is off-site.
        return request.redirect(redirect_url, local=False)

    # === HELPERS === #

    @staticmethod
    def _redirect_error(path, message):
        """Send the customer to ``path`` with a readable, safely encoded message."""
        return request.redirect("%s?%s" % (path, urlencode({"error": str(message)[:120]})))

    def _get_cart(self):
        """The open cart of the logged-in customer, if any."""
        return self.env["vuma.portal.cart"].sudo().search([
            ("partner_id", "=", self.env.user.partner_id.id),
            ("state", "=", "active"),
        ], limit=1)

    def _create_payment(self, invoices):
        """Create a Transaction Junction payment covering the given invoices and
        return the hosted payment page URL the customer is sent to."""
        invoices = invoices.exists().filtered(lambda inv: inv.state == "posted")
        if not invoices:
            raise UserError(_lt("There is nothing to pay on this page."))
        provider = self.env["payment.provider"].sudo().search(
            [("code", "=", "tj")], order="is_published desc, id", limit=1
        )
        if not provider:
            raise UserError(_lt("Online payment is not available right now."))
        amount = sum(invoices.mapped("amount_residual"))
        if amount <= 0:
            raise UserError(_lt("These invoices are already fully paid."))
        currencies = invoices.mapped("currency_id")
        if len(currencies) != 1:
            raise UserError(_lt("These invoices are not all in the same currency."))
        partners = invoices.commercial_partner_id
        if len(partners) != 1:
            raise UserError(_lt("These invoices do not all belong to one account."))

        # The charge is booked against a single company, so pick the one that
        # carries most of the money; each invoice is still settled in its own
        # company when the payment is allocated.
        per_company = {}
        for invoice in invoices:
            per_company[invoice.company_id] = (
                per_company.get(invoice.company_id, 0.0) + invoice.amount_residual
            )
        payment = self.env["vuma.tj.payment"].sudo().create({
            "name": "PORTAL-%s" % ",".join(invoices.mapped("name")),
            "partner_id": partners.id,
            "company_id": max(per_company, key=per_company.get).id,
            "provider_id": provider.id,
            "currency_id": currencies.id,
            "amount": amount,
            "invoice_ids": [Command.set(invoices.ids)],
        })
        return payment.action_start_payment()
