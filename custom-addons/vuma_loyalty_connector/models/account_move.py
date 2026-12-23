# -*- coding: utf-8 -*-
"""Account-sale and ecommerce invoice client for Vuma Loyalty."""
import logging

from odoo import fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = 'account.move'

    vuma_loyalty_connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Vuma Loyalty Store Tenant',
        readonly=True, copy=False, index=True)
    vuma_loyalty_points_earned = fields.Float(
        string='Loyalty Points Earned', readonly=True, copy=False)

    def _vuma_loyalty_sale_orders(self):
        return self.invoice_line_ids.sale_line_ids.order_id

    def _vuma_loyalty_get_connection(self):
        self.ensure_one()
        Connection = self.env['vuma.loyalty.connection'].sudo()
        orders = self._vuma_loyalty_sale_orders()
        if self.reversed_entry_id:
            orders |= self.reversed_entry_id._vuma_loyalty_sale_orders()
        for order in orders:
            connection = order._vuma_loyalty_get_connection()
            if connection:
                return connection
        return Connection._vuma_find_for_company(self.company_id)

    def _vuma_loyalty_eligible_amount(self):
        """Net VAT-exclusive goods value, after any loyalty redemption line."""
        self.ensure_one()
        total = 0.0
        for line in self.invoice_line_ids:
            if line.display_type != 'product' or not line.product_id:
                continue
            sale_lines = line.sale_line_ids
            if any(sl.is_delivery for sl in sale_lines):
                continue
            is_product = line.product_id.product_tmpl_id.vuma_loyalty_redemption_product
            sale_flag = False
            if 'vuma_loyalty_redemption' in sale_lines._fields:
                sale_flag = any(sl.vuma_loyalty_redemption for sl in sale_lines)
            is_redemption = bool(sale_flag or (not sale_lines and is_product))
            if is_product and not is_redemption:
                continue
            total += line.price_subtotal
        if self.move_type == 'out_refund':
            total = -total
        return total

    def _post(self, soft=True):
        result = super()._post(soft=soft)
        for move in self.filtered(
                lambda m: m.state == 'posted'
                and m.move_type in ('out_invoice', 'out_refund')):
            try:
                with self.env.cr.savepoint():
                    move._vuma_loyalty_process_posted_move()
            except UserError as exc:
                _logger.info("Vuma Loyalty invoice sync skipped on %s: %s", move.name, exc)
        return result

    def _vuma_loyalty_process_posted_move(self):
        self.ensure_one()
        if 'pos_order_ids' in self._fields and self.pos_order_ids:
            return
        connection = self._vuma_loyalty_get_connection()
        if not connection:
            return
        partner = self.partner_id.commercial_partner_id if self.partner_id else False
        if not partner:
            return
        ext, customer = connection._vuma_partner_customer(partner)
        if self.move_type == 'out_refund':
            self._vuma_loyalty_reverse_credit_note(connection, ext)
            return
        # Website orders already earned on confirmation; do not count twice.
        if any(order.website_id for order in self._vuma_loyalty_sale_orders()):
            return
        eligible = self._vuma_loyalty_eligible_amount()
        if eligible <= 0:
            return
        payload = {
            'external_customer_id': ext,
            'amount': eligible,
            'source_model': 'account.move',
            'source_id': str(self.id),
            'source_ref': self.name,
            'channel': 'account',
            'customer': customer,
            'description': "Account invoice %s" % self.name,
        }
        result, event = connection._vuma_send_or_queue('earn', payload)
        if result:
            self.sudo().write({
                'vuma_loyalty_connection_id': connection.id,
                'vuma_loyalty_points_earned': float(result.get('points_earned') or 0.0),
            })
        elif event:
            self.sudo().write({'vuma_loyalty_connection_id': connection.id})

    def _vuma_loyalty_reverse_credit_note(self, connection, ext):
        self.ensure_one()
        refund_amount = -self._vuma_loyalty_eligible_amount()
        if refund_amount <= 0 or not self.reversed_entry_id:
            return
        original = self.reversed_entry_id
        orders = original._vuma_loyalty_sale_orders()
        website_orders = orders.filtered('website_id')
        if website_orders:
            original_model, original_id = 'sale.order', str(website_orders[0].id)
        else:
            original_model, original_id = 'account.move', str(original.id)
        payload = {
            'original_source_model': original_model,
            'original_source_id': original_id,
            'refund_amount': refund_amount,
            'source_model': 'account.move',
            'source_id': str(self.id),
            'source_ref': self.name,
            'external_customer_id': ext,
            'description': "Credit note reversal %s against %s" % (self.name, original.name),
        }
        result, event = connection._vuma_send_or_queue('reverse_earn', payload)
        if result and result.get('reversed'):
            self.sudo().write({
                'vuma_loyalty_connection_id': connection.id,
                'vuma_loyalty_points_earned': -float(result.get('points_reversed') or 0.0),
            })
        elif event:
            self.sudo().write({'vuma_loyalty_connection_id': connection.id})
