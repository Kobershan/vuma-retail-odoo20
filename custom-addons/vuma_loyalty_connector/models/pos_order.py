# -*- coding: utf-8 -*-
"""POS integration client for the external Vuma Loyalty service."""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    vuma_loyalty_redemption = fields.Boolean(
        string='Vuma Loyalty Redemption', default=False, copy=False)
    vuma_loyalty_points = fields.Float(
        string='Vuma Loyalty Points', default=0.0, copy=False)

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        fields_list += ['vuma_loyalty_redemption', 'vuma_loyalty_points']
        return fields_list

    @api.constrains('vuma_loyalty_redemption', 'vuma_loyalty_points', 'product_id')
    def _check_vuma_loyalty_redemption_line(self):
        for line in self:
            is_product = bool(
                line.product_id
                and line.product_id.product_tmpl_id.vuma_loyalty_redemption_product)
            if is_product and not line.vuma_loyalty_redemption:
                raise ValidationError(_(
                    "The Vuma Loyalty redemption product can only be used on "
                    "a flagged Vuma Loyalty redemption line."))
            if line.vuma_loyalty_redemption:
                if not is_product:
                    raise ValidationError(_(
                        "A Vuma Loyalty redemption line must use the Vuma "
                        "Loyalty redemption product."))
                if line.vuma_loyalty_points <= 0:
                    raise ValidationError(_(
                        "A Vuma Loyalty redemption line must state the "
                        "positive number of points being redeemed."))


class PosOrder(models.Model):
    _inherit = 'pos.order'

    vuma_loyalty_connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Vuma Loyalty Store Tenant',
        readonly=True, copy=False)
    vuma_loyalty_settled = fields.Boolean(
        string='Vuma Loyalty Settled', default=False, readonly=True, copy=False)
    vuma_loyalty_points_earned = fields.Float(
        string='Loyalty Points Earned', readonly=True, copy=False)
    vuma_loyalty_points_redeemed = fields.Float(
        string='Loyalty Points Redeemed', readonly=True, copy=False)
    vuma_loyalty_redemption_amount = fields.Monetary(
        string='Loyalty Redemption', currency_field='currency_id',
        readonly=True, copy=False)

    def _process_saved_order(self, draft):
        result = super()._process_saved_order(draft)
        if not draft and self.state == 'paid' and not self.vuma_loyalty_settled:
            self._vuma_loyalty_settle()
        return result

    def _vuma_loyalty_redemption_lines(self):
        self.ensure_one()
        return self.lines.filtered('vuma_loyalty_redemption')

    def _vuma_loyalty_purchase_base(self):
        self.ensure_one()
        total = 0.0
        for line in self.lines:
            if line.vuma_loyalty_redemption:
                continue
            if line.product_id.product_tmpl_id.vuma_loyalty_redemption_product:
                continue
            if line.qty <= 0:
                continue
            total += line.price_subtotal_incl
        return max(0.0, total)

    def _vuma_loyalty_eligible_subtotal(self):
        self.ensure_one()
        total = 0.0
        for line in self.lines:
            is_redemption_product = bool(
                line.product_id.product_tmpl_id.vuma_loyalty_redemption_product)
            if is_redemption_product and not line.vuma_loyalty_redemption:
                continue
            if not is_redemption_product and hasattr(line, '_is_tip_line') and line._is_tip_line():
                continue
            total += line.price_subtotal
        return max(0.0, total)

    def _vuma_loyalty_mark_settled(self, connection=None, **extra):
        self.ensure_one()
        vals = {'vuma_loyalty_settled': True}
        if connection:
            vals['vuma_loyalty_connection_id'] = connection.id
        vals.update(extra)
        self.sudo().write(vals)

    def _vuma_loyalty_settle(self):
        self.ensure_one()
        connection = self.config_id._vuma_loyalty_get_connection()
        redemption_lines = self._vuma_loyalty_redemption_lines()
        if not connection:
            if redemption_lines:
                raise UserError(_(
                    "Vuma Loyalty is not configured for this till. Ask an "
                    "administrator to add a Vuma Loyalty connection and link it "
                    "to this Point of Sale."))
            self._vuma_loyalty_mark_settled()
            return
        if self.is_refund or self.amount_total < 0:
            self._vuma_loyalty_refund_order(connection)
            return
        partner = self.partner_id.sudo() if self.partner_id else False
        if not partner:
            if redemption_lines:
                raise UserError(_(
                    "Select the customer before redeeming Vuma Loyalty points."))
            self._vuma_loyalty_mark_settled(connection)
            return
        ext, customer = connection._vuma_partner_customer(partner)
        currency = self.currency_id
        purchase_base = self._vuma_loyalty_purchase_base()
        redemption_points = sum(
            line.vuma_loyalty_points * line.qty for line in redemption_lines if line.qty > 0)
        redemption_amount = currency.round(-sum(line.price_subtotal for line in redemption_lines))
        redeemed = 0.0
        if redemption_lines:
            result = connection.redeem(
                ext, redemption_points, purchase_base, 'pos.order', str(self.id), self.name,
                channel='pos', expected_value=redemption_amount,
                description="POS redemption %s" % self.name,
            )
            redeemed = float(result.get('points_redeemed') or redemption_points)
        eligible = self._vuma_loyalty_eligible_subtotal()
        earned = 0.0
        if eligible > 0:
            payload = {
                'external_customer_id': ext,
                'amount': eligible,
                'source_model': 'pos.order',
                'source_id': str(self.id),
                'source_ref': self.name,
                'channel': 'pos',
                'customer': customer,
                'description': "POS purchase %s" % self.name,
            }
            result, event = connection._vuma_send_or_queue('earn', payload)
            if result:
                earned = float(result.get('points_earned') or 0.0)
            elif event:
                _logger.info("Vuma Loyalty POS earning for %s queued as event %s", self.name, event.id)
        self._vuma_loyalty_mark_settled(
            connection,
            vuma_loyalty_points_earned=earned,
            vuma_loyalty_points_redeemed=redeemed if redemption_lines else 0.0,
            vuma_loyalty_redemption_amount=redemption_amount if redemption_lines else 0.0,
        )

    def _vuma_loyalty_refund_order(self, connection):
        """Ask Vuma Loyalty to claw back points on the refunded lines."""
        self.ensure_one()
        originals = self.lines.mapped('refunded_orderline_id.order_id')
        for original in originals:
            refunded_lines = self.lines.filtered(
                lambda l: l.refunded_orderline_id.order_id == original
                and not l.vuma_loyalty_redemption
                and not l.product_id.product_tmpl_id.vuma_loyalty_redemption_product
                and l.price_subtotal < 0)
            refund_eligible = abs(sum(refunded_lines.mapped('price_subtotal')))
            if refund_eligible <= 0:
                continue
            partner = original.partner_id.sudo() or (self.partner_id.sudo() if self.partner_id else False)
            if not partner:
                continue
            ext, _customer = connection._vuma_partner_customer(partner)
            payload = {
                'original_source_model': 'pos.order',
                'original_source_id': str(original.id),
                'refund_amount': refund_eligible,
                'source_model': 'pos.order',
                'source_id': str(self.id),
                'source_ref': self.name,
                'external_customer_id': ext,
                'description': "POS refund %s against %s" % (self.name, original.name),
            }
            connection._vuma_send_or_queue('reverse_earn', payload)
        self._vuma_loyalty_mark_settled(connection)
