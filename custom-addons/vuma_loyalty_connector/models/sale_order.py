# -*- coding: utf-8 -*-
"""Ecommerce and account-sale integration client for Vuma Loyalty."""
import logging

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    vuma_loyalty_redemption = fields.Boolean(
        string='Vuma Loyalty Redemption', default=False, copy=False)
    vuma_loyalty_points = fields.Float(
        string='Vuma Loyalty Points', default=0.0, copy=False)

    @api.constrains('vuma_loyalty_redemption', 'vuma_loyalty_points', 'product_id')
    def _check_vuma_loyalty_redemption_line(self):
        for line in self:
            is_product = bool(
                line.product_id
                and line.product_id.product_tmpl_id.vuma_loyalty_redemption_product)
            if is_product and not line.vuma_loyalty_redemption:
                raise ValidationError(_(
                    "The Vuma Loyalty redemption product can only be used on "
                    "a Vuma Loyalty redemption line."))
            if line.vuma_loyalty_redemption:
                if not is_product:
                    raise ValidationError(_(
                        "A Vuma Loyalty redemption line must use the Vuma "
                        "Loyalty redemption product."))
                if line.vuma_loyalty_points <= 0:
                    raise ValidationError(_(
                        "A Vuma Loyalty redemption line must state the "
                        "positive number of points being redeemed."))


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    vuma_loyalty_connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Vuma Loyalty Store Tenant',
        compute='_compute_vuma_loyalty_connection', store=True, readonly=True,
        compute_sudo=True)
    vuma_loyalty_points_spent = fields.Float(
        string='Loyalty Points Redeemed', readonly=True, copy=False)
    vuma_loyalty_redemption_amount = fields.Monetary(
        string='Loyalty Redemption', currency_field='currency_id',
        readonly=True, copy=False)
    vuma_loyalty_points_earned = fields.Float(
        string='Loyalty Points Earned', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for raw_vals in vals_list:
            vals = dict(raw_vals)
            if vals.get('website_id') and 'vuma_is_mixed_basket' in self._fields:
                vals['vuma_is_mixed_basket'] = False
            prepared.append(vals)
        return super().create(prepared)

    @api.depends('website_id', 'company_id')
    def _compute_vuma_loyalty_connection(self):
        Connection = self.env['vuma.loyalty.connection'].sudo()
        for order in self:
            connection = (
                order.website_id.sudo().vuma_loyalty_connection_id
                if order.website_id else Connection)
            if not connection:
                connection = Connection._vuma_find_for_company(order.company_id)
            order.vuma_loyalty_connection_id = connection

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _vuma_loyalty_get_connection(self):
        self.ensure_one()
        if self.website_id and self.website_id.sudo().vuma_loyalty_connection_id:
            return self.website_id.sudo().vuma_loyalty_connection_id
        if self.vuma_loyalty_connection_id:
            return self.vuma_loyalty_connection_id
        return self.env['vuma.loyalty.connection']._vuma_find_for_company(self.company_id)

    def _vuma_loyalty_get_channel(self):
        self.ensure_one()
        return 'ecommerce' if self.website_id else 'account'

    def _vuma_loyalty_eligible_amount(self):
        self.ensure_one()
        total = 0.0
        for line in self.order_line:
            if line.display_type:
                continue
            if line.product_id and line.product_id.product_tmpl_id.vuma_loyalty_redemption_product:
                continue
            if 'is_delivery' in line._fields and line.is_delivery:
                continue
            total += line.price_subtotal
        return max(0.0, total)

    def _vuma_loyalty_redemption_lines(self):
        self.ensure_one()
        return self.order_line.filtered('vuma_loyalty_redemption')

    def _vuma_loyalty_customer(self):
        self.ensure_one()
        return self.env['vuma.loyalty.connection']._vuma_partner_customer(self.partner_id)

    # ------------------------------------------------------------------
    # Applying and removing points
    # ------------------------------------------------------------------
    def _vuma_loyalty_apply_points(self, points):
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "Loyalty points can only be changed while the order is a "
                "quotation or shopping cart."))
        points = float(points or 0.0)
        if points <= 0:
            self._vuma_loyalty_clear_points()
            return True
        if 'vuma_is_mixed_basket' in self._fields and self.vuma_is_mixed_basket:
            raise UserError(_(
                "Vuma Loyalty points cannot be redeemed on a mixed-basket "
                "quote. Use a single-store order, or redeem at the till."))
        connection = self._vuma_loyalty_get_connection()
        if not connection:
            raise UserError(_(
                "This order is not linked to a Vuma Loyalty store tenant. Ask "
                "an administrator to configure a Vuma Loyalty connection."))
        if not self.partner_id:
            raise UserError(_("Select a customer before redeeming Vuma Loyalty points."))
        channel = self._vuma_loyalty_get_channel()
        ext, _customer = self._vuma_loyalty_customer()
        base_amount = self._vuma_loyalty_eligible_amount()
        quote = connection.quote_redemption(ext, base_amount, channel=channel, points=points)
        value = float(quote.get('value') or quote.get('max_redeem_value') or 0.0)
        product = self.env.ref(
            'vuma_loyalty_connector.product_vuma_loyalty_redemption', raise_if_not_found=False)
        if not product:
            raise UserError(_("The Vuma Loyalty redemption product is missing."))
        self._vuma_loyalty_redemption_lines().unlink()
        self.env['sale.order.line'].sudo().create({
            'order_id': self.id,
            'product_id': product.id,
            'name': _("Vuma Loyalty redemption - %(points)s points", points=points),
            'product_uom_qty': 1.0,
            'price_unit': -value,
            'tax_ids': [Command.clear()],
            'vuma_loyalty_redemption': True,
            'vuma_loyalty_points': points,
        })
        self.sudo().write({
            'vuma_loyalty_connection_id': connection.id,
            'vuma_loyalty_points_spent': points,
            'vuma_loyalty_redemption_amount': value,
        })
        return True

    def _vuma_loyalty_clear_points(self):
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "Loyalty points can only be removed while the order is a "
                "quotation or shopping cart."))
        self._vuma_loyalty_redemption_lines().unlink()
        self.sudo().write({
            'vuma_loyalty_points_spent': 0.0,
            'vuma_loyalty_redemption_amount': 0.0,
        })
        return True

    def _vuma_loyalty_revalidate_redemption(self):
        self.ensure_one()
        if self.state not in ('draft', 'sent') or self.vuma_loyalty_points_spent <= 0:
            return
        connection = self._vuma_loyalty_get_connection()
        if not connection or not self.partner_id:
            self._vuma_loyalty_clear_points()
            return
        channel = self._vuma_loyalty_get_channel()
        ext, _customer = self._vuma_loyalty_customer()
        base_amount = self._vuma_loyalty_eligible_amount()
        try:
            quote = connection.quote_redemption(
                ext, base_amount, channel=channel, points=self.vuma_loyalty_points_spent)
        except UserError:
            try:
                quote = connection.quote_redemption(ext, base_amount, channel=channel)
            except UserError:
                self._vuma_loyalty_clear_points()
                return
            max_points = float(quote.get('max_redeem_points') or quote.get('max_points') or 0.0)
            if max_points > 0:
                try:
                    self._vuma_loyalty_apply_points(max_points)
                    return
                except UserError:
                    pass
            self._vuma_loyalty_clear_points()
            return
        if float(quote.get('points') or 0.0) + 1e-6 < self.vuma_loyalty_points_spent:
            self._vuma_loyalty_clear_points()

    def _verify_cart_after_update(self):
        result = super()._verify_cart_after_update()
        for order in self:
            if order.vuma_loyalty_points_spent:
                order._vuma_loyalty_revalidate_redemption()
        return result

    # ------------------------------------------------------------------
    # Order lifecycle
    # ------------------------------------------------------------------
    def _action_confirm(self):
        result = super()._action_confirm()
        for order in self.filtered(lambda o: o.state == 'sale'):
            order._vuma_loyalty_on_confirm()
        return result

    def _vuma_loyalty_on_confirm(self):
        self.ensure_one()
        connection = self._vuma_loyalty_get_connection()
        if not connection:
            if self.vuma_loyalty_points_spent > 0:
                raise UserError(_(
                    "This order uses Vuma Loyalty points but has no Vuma Loyalty "
                    "connection."))
            return
        if not self.partner_id:
            if self.vuma_loyalty_points_spent > 0:
                raise UserError(_("Select a customer to redeem Vuma Loyalty points."))
            return
        channel = self._vuma_loyalty_get_channel()
        ext, customer = self._vuma_loyalty_customer()
        if self.vuma_loyalty_points_spent > 0:
            try:
                connection.redeem(
                    ext, self.vuma_loyalty_points_spent, self._vuma_loyalty_eligible_amount(),
                    'sale.order', str(self.id), self.name, channel=channel,
                    expected_value=self.vuma_loyalty_redemption_amount,
                    description="Sale order redemption %s" % self.name,
                )
            except UserError as exc:
                raise UserError(_(
                    "The Vuma Loyalty discount on this order could not be "
                    "confirmed: %s Remove or update the points and try again.", exc))
        if channel == 'ecommerce':
            eligible = max(
                0.0,
                self._vuma_loyalty_eligible_amount() - self.vuma_loyalty_redemption_amount)
            if eligible <= 0:
                return
            payload = {
                'external_customer_id': ext,
                'amount': eligible,
                'source_model': 'sale.order',
                'source_id': str(self.id),
                'source_ref': self.name,
                'channel': 'ecommerce',
                'customer': customer,
                'description': "Online purchase %s" % self.name,
            }
            result, event = connection._vuma_send_or_queue('earn', payload)
            if result:
                self.sudo().write({
                    'vuma_loyalty_points_earned': float(result.get('points_earned') or 0.0)})
            elif event:
                _logger.info("Vuma Loyalty online earning for %s queued as event %s", self.name, event.id)

    def _action_cancel(self):
        result = super()._action_cancel()
        for order in self:
            order._vuma_loyalty_on_cancel()
        return result

    def _vuma_loyalty_on_cancel(self):
        self.ensure_one()
        connection = self._vuma_loyalty_get_connection()
        if not connection or not self.partner_id:
            return
        ext, _customer = self._vuma_loyalty_customer()
        if self.vuma_loyalty_points_spent > 0:
            connection._vuma_send_or_queue('return_redemption', {
                'original_source_model': 'sale.order',
                'original_source_id': str(self.id),
                'source_model': 'sale.order.cancel',
                'source_id': str(self.id),
                'source_ref': self.name,
                'external_customer_id': ext,
                'description': "Cancelled order redemption return %s" % self.name,
            })
        connection._vuma_send_or_queue('reverse_earn', {
            'original_source_model': 'sale.order',
            'original_source_id': str(self.id),
            'refund_amount': self._vuma_loyalty_eligible_amount(),
            'source_model': 'sale.order.cancel',
            'source_id': str(self.id),
            'source_ref': self.name,
            'external_customer_id': ext,
            'description': "Cancelled order earn reversal %s" % self.name,
        })

    # ------------------------------------------------------------------
    # UI actions
    # ------------------------------------------------------------------
    def action_vuma_loyalty_open_redeem_wizard(self):
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_("Loyalty points can only be redeemed on a quotation or cart."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Redeem Vuma Loyalty Points'),
            'res_model': 'vuma.loyalty.connector.redeem.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    def action_vuma_loyalty_remove_points(self):
        self.ensure_one()
        self._vuma_loyalty_clear_points()
        return True
