# -*- coding: utf-8 -*-
from odoo import api, fields, models


class VumaPortalCartLine(models.Model):
    """A single cart line; the company is the source (stock owner) company."""

    _name = "vuma.portal.cart.line"
    _description = "Vuma Customer Portal Cart Line"
    _order = "id desc"

    cart_id = fields.Many2one(
        string="Cart", comodel_name="vuma.portal.cart", ondelete="cascade", required=True, index=True
    )
    product_id = fields.Many2one(
        string="Product", comodel_name="product.product", required=True, index=True
    )
    quantity = fields.Float(string="Quantity", required=True, default=1.0)
    company_id = fields.Many2one(
        string="Company", comodel_name="res.company", required=True, help="Source company."
    )
    currency_id = fields.Many2one(
        string="Currency", related="cart_id.currency_id", readonly=True
    )
    price_unit = fields.Float(
        string="Unit Price", related="product_id.list_price", readonly=True
    )
    amount_subtotal = fields.Float(
        string="Subtotal", compute="_compute_amount_subtotal", readonly=True
    )

    @api.depends("quantity", "price_unit")
    def _compute_amount_subtotal(self):
        for line in self:
            line.amount_subtotal = line.quantity * (line.price_unit or 0.0)
