# -*- coding: utf-8 -*-
"""Website cart integration with the external Vuma Loyalty service."""
from odoo import _
from odoo.exceptions import UserError
from odoo.http import request, route

from odoo.addons.website_sale.controllers.cart import Cart


class Cart(Cart):
    def _cart_values(self, **_post):
        values = super()._cart_values(**_post)
        values['vuma_loyalty'] = self._vuma_loyalty_cart_info()
        return values

    def _vuma_loyalty_cart_info(self):
        order = request.cart
        info = {
            'enabled': False,
            'reason': '',
            'login_required': False,
            'error': None,
            'success': None,
            'order_id': order.id if order else False,
            'member_name': '',
            'member_code': '',
            'tier_name': '',
            'shop_name': '',
            'points_balance': 0.0,
            'point_value': 0.0,
            'max_redeem_points': 0.0,
            'max_redeem_value': 0.0,
            'min_redemption_points': 0.0,
            'applied_points': 0.0,
            'applied_value': 0.0,
        }
        if not order:
            return info
        env = request.env
        connection = env['vuma.loyalty.connection'].sudo()._vuma_find_for_website(env.website)
        if not connection:
            info['reason'] = _(
                "Vuma Loyalty is not connected to this website yet.")
            return info
        error = request.session.pop('vuma_loyalty_error', None)
        success = request.session.pop('vuma_loyalty_success', None)
        info.update({
            'enabled': True,
            'error': error,
            'success': success,
            'shop_name': connection.name,
            'applied_points': order.vuma_loyalty_points_spent,
            'applied_value': order.vuma_loyalty_redemption_amount,
        })
        if env.user._is_public():
            info['login_required'] = True
            return info
        try:
            tenant = connection.get_tenant_info()
            if not (tenant.get('channels') or {}).get('ecommerce'):
                info['enabled'] = False
                info['reason'] = (
                    (tenant.get('channel_reasons') or {}).get('ecommerce')
                    or _("Online rewards are not enabled for this store."))
                return info
            info['shop_name'] = tenant.get('name') or connection.name
            partner = env.user.partner_id.commercial_partner_id
            ext, customer = connection._vuma_partner_customer(partner)
            purchase_amount = order._vuma_loyalty_eligible_amount()
            member = connection.resolve_member(
                ext, name=customer.get('name'), email=customer.get('email'),
                phone=customer.get('phone'), birthday=customer.get('birthday'),
                create=bool(tenant.get('auto_enrol')), purchase_amount=purchase_amount,
                channel='ecommerce')
        except UserError as exc:
            info['reason'] = str(exc)
            return info
        quote = member.get('quote') or {}
        info.update({
            'member_name': member.get('name') or env.user.name,
            'member_code': member.get('member_code') or '',
            'tier_name': (member.get('tier') or {}).get('name') or '',
            'shop_name': member.get('store_name') or info['shop_name'],
            'points_balance': float((member.get('wallet') or {}).get('points_balance') or 0.0),
            'point_value': float(quote.get('point_value') or 0.0),
            'max_redeem_points': float(quote.get('max_redeem_points') or quote.get('max_points') or 0.0),
            'max_redeem_value': float(quote.get('max_redeem_value') or quote.get('max_value') or 0.0),
            'min_redemption_points': float(quote.get('min_redemption_points') or 0.0),
        })
        return info

    @route('/vuma/loyalty/apply', type='http', auth='user', methods=['POST'],
           website=True, csrf=True)
    def vuma_loyalty_apply(self, points=None, remove=None, **post):
        order = request.cart
        if not order:
            return request.redirect('/shop/cart')
        try:
            if remove or not points or float(points) <= 0:
                order._vuma_loyalty_clear_points()
                request.session['vuma_loyalty_success'] = _(
                    "Vuma Loyalty points removed from this cart.")
            else:
                order._vuma_loyalty_apply_points(float(points))
                request.session['vuma_loyalty_success'] = _(
                    "Vuma Loyalty points applied to this cart.")
        except ValueError:
            request.session['vuma_loyalty_error'] = _(
                "Enter a valid number of Vuma Loyalty points.")
        except UserError as exc:
            request.session['vuma_loyalty_error'] = str(exc)
        return request.redirect('/shop/cart')
