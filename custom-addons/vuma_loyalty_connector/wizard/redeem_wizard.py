# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaLoyaltyRedeemWizard(models.TransientModel):
    _name = 'vuma.loyalty.connector.redeem.wizard'
    _description = 'Redeem Vuma Loyalty Points on a Sale Order'

    order_id = fields.Many2one(
        'sale.order', string='Sales Order', required=True, readonly=True, ondelete='cascade')
    connection_id = fields.Many2one(
        'vuma.loyalty.connection', string='Store Tenant', readonly=True)
    shop_name = fields.Char(string='Store', readonly=True)
    member_code = fields.Char(string='Member Code', readonly=True)
    tier_name = fields.Char(string='Tier', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    available_points = fields.Float(string='Points at this Store', readonly=True)
    max_points = fields.Float(string='Maximum Usable on this Order', readonly=True)
    point_value = fields.Float(string='Value per Point', readonly=True)
    current_points = fields.Float(string='Points Already Applied', readonly=True)
    points = fields.Float(string='Points to Redeem', default=0.0)
    message = fields.Text(string='Loyalty Summary', readonly=True)

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        order_id = (
            defaults.get('order_id') or self.env.context.get('default_order_id')
            or self.env.context.get('active_id'))
        order = self.env['sale.order'].sudo().browse(int(order_id or 0)).exists()
        if not order:
            return defaults
        defaults.update(self._vuma_loyalty_values(order))
        return defaults

    def _vuma_loyalty_values(self, order):
        connection = order._vuma_loyalty_get_connection()
        channel = order._vuma_loyalty_get_channel()
        values = {
            'order_id': order.id,
            'connection_id': connection.id if connection else False,
            'shop_name': connection.name if connection else '',
            'currency_id': order.currency_id.id,
            'current_points': order.vuma_loyalty_points_spent,
            'available_points': 0.0,
            'max_points': 0.0,
            'point_value': 0.0,
            'points': order.vuma_loyalty_points_spent or 0.0,
            'message': '',
        }
        if not connection:
            values['message'] = _(
                "This order is not linked to a Vuma Loyalty store tenant.")
            return values
        if not order.partner_id:
            values['message'] = _("Select a customer before using Vuma Loyalty points.")
            return values
        ext, _customer = order._vuma_loyalty_customer()
        base_amount = order._vuma_loyalty_eligible_amount()
        try:
            member = connection.lookup_member(ext, base_amount, channel)
            quote = connection.quote_redemption(ext, base_amount, channel=channel)
        except UserError as exc:
            values['message'] = str(exc)
            return values
        values.update({
            'shop_name': member.get('store_name') or connection.name,
            'member_code': member.get('member_code'),
            'tier_name': (member.get('tier') or {}).get('name') or '',
            'available_points': float((member.get('wallet') or {}).get('points_balance') or 0.0),
            'max_points': float(quote.get('max_redeem_points') or quote.get('max_points') or 0.0),
            'point_value': float(quote.get('point_value') or 0.0),
            'message': _(
                "Member %(code)s (%(tier)s) has %(balance)s points at %(shop)s. "
                "Up to %(max)s points may be used on this order. Points held at "
                "other stores cannot be used here.",
                code=member.get('member_code') or '',
                tier=values['tier_name'] or _("No tier"),
                balance=values['available_points'],
                shop=values['shop_name'],
                max=values['max_points'],
            ),
        })
        if not values['points'] and values['max_points'] > 0:
            values['points'] = values['max_points']
        return values

    def action_apply(self):
        self.ensure_one()
        if self.points <= 0:
            raise UserError(_("Enter a positive number of points to redeem."))
        self.order_id.sudo()._vuma_loyalty_apply_points(self.points)
        return {'type': 'ir.actions.act_window_close'}

    def action_apply_max(self):
        self.ensure_one()
        self.write({'points': self.max_points})
        return self.action_apply()

    def action_remove(self):
        self.ensure_one()
        self.order_id.sudo()._vuma_loyalty_clear_points()
        return {'type': 'ir.actions.act_window_close'}
