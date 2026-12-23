# -*- coding: utf-8 -*-
"""B2B portal enhancements: reorder and credit visibility."""
from urllib.parse import urlencode

from odoo import http
from odoo.http import request


class VumaCommercialPortal(http.Controller):

    def _get_cart(self):
        return request.env['vuma.portal.cart'].sudo().search([
            ('partner_id', '=', request.env.user.partner_id.id),
            ('state', '=', 'active'),
        ], limit=1)

    def _redirect_error(self, path, message):
        return request.redirect("%s?%s" % (path, urlencode({"error": str(message)[:120]})))

    def _vuma_add_to_cart(self, product, quantity, company):
        cart = self._get_cart()
        if not cart:
            cart = request.env['vuma.portal.cart'].sudo().create({
                'partner_id': request.env.user.partner_id.id,
                'state': 'active',
            })
        line = cart.line_ids.filtered(
            lambda l: l.product_id == product and l.company_id == company)[:1]
        if line:
            line.quantity += quantity
        else:
            request.env['vuma.portal.cart.line'].sudo().create({
                'cart_id': cart.id,
                'product_id': product.id,
                'quantity': quantity,
                'company_id': company.id,
            })

    def _vuma_partner_invoices(self):
        partner = request.env.user.partner_id
        partners = partner | partner.commercial_partner_id
        return request.env['account.move'].sudo().search([
            ('partner_id', 'in', partners.ids),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
        ], order='invoice_date_due asc, id desc', limit=100)

    @http.route("/my/reorder/invoice/<int:invoice_id>", type="http", auth="user",
                website=True, methods=["POST"], sitemap=False)
    def vuma_portal_reorder_invoice(self, invoice_id, **kw):
        invoice = request.env['account.move'].sudo().browse(int(invoice_id))
        allowed = self._vuma_partner_invoices()
        if invoice not in allowed:
            return self._redirect_error("/my/invoices", "That invoice is not on your account.")
        count = 0
        for line in invoice.invoice_line_ids.filtered(
                lambda l: l.display_type == 'product' and l.product_id):
            self._vuma_add_to_cart(
                line.product_id, line.quantity, invoice.company_id)
            count += 1
        if not count:
            return self._redirect_error("/my/invoices", "That invoice has no reorderable products.")
        return request.redirect("/my/cart")

    @http.route("/my/reorder/order/<int:order_id>", type="http", auth="user",
                website=True, methods=["POST"], sitemap=False)
    def vuma_portal_reorder_order(self, order_id, **kw):
        order = request.env['sale.order'].sudo().browse(int(order_id))
        partner = request.env.user.partner_id
        if order.partner_id not in (partner | partner.commercial_partner_id):
            return self._redirect_error("/my/orders", "That order is not on your account.")
        count = 0
        for line in order.order_line.filtered(lambda l: l.product_id):
            self._vuma_add_to_cart(
                line.product_id, line.product_uom_qty, order.company_id)
            count += 1
        if not count:
            return self._redirect_error("/my/orders", "That order has no reorderable products.")
        return request.redirect("/my/cart")

    @http.route("/my/credit", type="http", auth="user", website=True, sitemap=False)
    def vuma_portal_credit(self, **kw):
        user_partner = request.env.user.partner_id
        partner = user_partner.commercial_partner_id or user_partner
        invoices = self._vuma_partner_invoices()
        limit = (
            getattr(partner, 'vuma_group_credit_limit', 0.0)
            or getattr(partner, 'credit_limit', 0.0)
            or 0.0)
        exposure = getattr(partner, 'vuma_group_exposure', 0.0) or 0.0
        overdue = getattr(partner, 'vuma_group_overdue', 0.0) or 0.0
        open_invoices = invoices.filtered(lambda inv: inv.amount_residual > 0)
        return request.render("vuma_commercial_ops.portal_credit", {
            "partner": partner,
            "credit_limit": limit,
            "exposure": exposure,
            "overdue": overdue,
            "available": max(limit - exposure, 0.0) if limit else 0.0,
            "open_invoices": open_invoices,
        })
