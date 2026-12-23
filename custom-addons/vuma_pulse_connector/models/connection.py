# -*- coding: utf-8 -*-
"""Vuma Pulse connection: catalogue sync, customer sync and order import."""
import json
import logging
import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

APPLIED_ON_MAP = {
    '0_product_variant': 'variant',
    '1_product': 'product',
    '2_product_category': 'category',
    '3_global': 'global',
}


class PulseOrderRejected(Exception):
    """A business rule in Vuma Retail refuses this Pulse order."""


class VumaPulseConnection(models.Model):
    _name = 'vuma.pulse.connection'
    _description = 'Vuma Pulse Service Connection (Supplier Tenant)'
    _order = 'sequence, name, id'

    name = fields.Char(string='Supplier / Tenant Name', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    auto_sync = fields.Boolean(
        string='Automatic Sync', default=True,
        help="Scheduled actions sync the catalogue and pull orders every 5 minutes.")
    company_id = fields.Many2one(
        'res.company', string='Vuma Retail Company', required=True,
        default=lambda self: self.env.company,
        help="The Vuma Retail company whose catalogue, price lists, customers and sales orders use this connection.")
    base_url = fields.Char(
        string='Vuma Pulse Base URL', required=True,
        default=lambda self: self.env['ir.config_parameter'].sudo().get_param(
            'vuma_pulse_connector.base_url', 'http://127.0.0.1:8076'),
        help="The address of the standalone Vuma Pulse service, for example "
             "https://pulse.example.com. Do not include /api/v1.")
    public_base_url = fields.Char(
        string='Public Vuma Retail URL',
        help="Optional public HTTPS address of this Vuma Retail server, for example "
             "https://vuma.example.com. When set, product images are sent to the Pulse shop.")
    api_key = fields.Char(
        string='Tenant API Key', required=True, copy=False,
        groups='base.group_system',
        help="The supplier tenant's own Vuma Pulse API key (starts with vp_live_). "
             "Every API call is scoped to this tenant.")
    timeout_seconds = fields.Integer(string='Timeout (seconds)', default=15)
    warehouse_ids = fields.Many2many(
        'stock.warehouse', string='Stores to Publish',
        domain="[('company_id', '=', company_id)]",
        help="Warehouses published to Vuma Pulse as the customer's selectable stores. "
             "Leave empty to publish every warehouse of the company.")
    cod_payment_term_id = fields.Many2one(
        'account.payment.term', string='COD Payment Term',
        help="Optional payment term set on sales orders imported from Vuma Pulse with "
             "Cash on Delivery payment. Leave empty to use the customer's normal terms.")
    last_check_at = fields.Datetime(string='Last Connection Test', readonly=True)
    last_check_status = fields.Char(string='Last Connection Result', readonly=True)
    last_tenant_name = fields.Char(string='Remote Tenant', readonly=True)
    last_plan_name = fields.Char(string='Remote Plan', readonly=True)
    last_subscription_state = fields.Char(string='Remote Subscription', readonly=True)
    last_is_entitled = fields.Boolean(string='Remote Sync Active', readonly=True)
    last_shop_url = fields.Char(string='Customer Shop URL', readonly=True)
    last_catalog_sync_at = fields.Datetime(string='Last Catalogue Sync', readonly=True)
    last_order_poll_at = fields.Datetime(string='Last Order Poll', readonly=True)
    last_stats = fields.Char(string='Last Sync Summary', readonly=True)
    last_error = fields.Text(string='Last Error', readonly=True)

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------
    @api.model
    def _vuma_find_for_company(self, company):
        if not company:
            return self.env['vuma.pulse.connection']
        return self.sudo().search([
            ('company_id', '=', company.id), ('active', '=', True),
        ], order='sequence, id', limit=1)

    @api.model
    def _pulse_money(self, value):
        return float(Decimal(str(float(value or 0.0))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    def _pulse_request(self, method, path, payload=None, params=None, timeout=None):
        self.ensure_one()
        base = (self.base_url or '').strip().rstrip('/')
        if not base:
            raise UserError(_("Set the Vuma Pulse Base URL on connection '%s'.", self.name))
        if base.endswith('/api/v1'):
            base = base[:-len('/api/v1')]
        url = base + path
        headers = {
            'Authorization': 'Bearer %s' % (self.sudo().api_key or '').strip(),
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'VumaRetail-PulseConnector/1.0',
        }
        request_timeout = timeout or self.timeout_seconds or 15
        try:
            response = requests.request(
                method.upper(), url, headers=headers,
                json=payload if payload is not None else None,
                params=params, timeout=request_timeout)
        except requests.RequestException as exc:
            _logger.warning("Vuma Pulse request failed %s %s: %s", method, url, exc)
            raise UserError(_(
                "Could not reach the Vuma Pulse service at %(url)s: %(error)s",
                url=base, error=exc))
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code >= 400 or (isinstance(data, dict) and data.get('ok') is False):
            error = data.get('error') if isinstance(data, dict) else None
            if isinstance(error, dict):
                message = error.get('message') or error.get('code') or response.text[:200]
            else:
                message = response.text[:300] or ('HTTP %s' % response.status_code)
            _logger.info("Vuma Pulse API error %s %s (HTTP %s): %s",
                         method, path, response.status_code, message)
            raise UserError(_("Vuma Pulse: %s", message))
        if not isinstance(data, dict):
            raise UserError(_("Vuma Pulse returned an unexpected response."))
        return data

    def get_tenant_info(self):
        self.ensure_one()
        return self._pulse_request('GET', '/api/v1/tenant').get('tenant') or {}

    def _apply_tenant_info(self, tenant):
        plan = tenant.get('plan') or {}
        base = (self.base_url or '').strip().rstrip('/')
        if base.endswith('/api/v1'):
            base = base[:-len('/api/v1')]
        shop_path = tenant.get('shop_path') or ''
        self.sudo().write({
            'last_check_at': fields.Datetime.now(),
            'last_check_status': 'OK',
            'last_tenant_name': tenant.get('name') or False,
            'last_plan_name': plan.get('name') or False,
            'last_subscription_state': tenant.get('subscription_state') or False,
            'last_is_entitled': bool(tenant.get('is_entitled')),
            'last_shop_url': (base + shop_path + '/login') if shop_path else False,
            'last_error': False,
        })
        return tenant

    def set_customer_credentials(self, external_customer_id, login, password):
        self.ensure_one()
        return self._pulse_request('POST', '/api/v1/customers/credentials', payload={
            'external_customer_id': str(external_customer_id),
            'login': login or '',
            'password': password or '',
        }).get('customer') or {}

    def _send_heartbeat(self, last_error=''):
        self.ensure_one()
        payload = {
            'last_error': last_error or '',
            'last_sync_at': self.last_catalog_sync_at.isoformat() if self.last_catalog_sync_at else '',
        }
        return self._pulse_request('POST', '/api/v1/heartbeat', payload=payload)

    def _send_heartbeat_safely(self, last_error=''):
        try:
            self._send_heartbeat(last_error)
        except Exception as exc:  # noqa: BLE001
            _logger.info("Vuma Pulse heartbeat failed for %s: %s", self.name, exc)

    # ------------------------------------------------------------------
    # Buttons / UI actions
    # ------------------------------------------------------------------
    def _notify(self, message, kind='success'):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.name,
                'message': message,
                'type': kind,
                'sticky': kind == 'danger',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_test_connection(self):
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                tenant = self.get_tenant_info()
                self._apply_tenant_info(tenant)
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            self.sudo().write({
                'last_check_at': fields.Datetime.now(),
                'last_check_status': 'FAILED: %s' % message[:200],
                'last_error': message,
            })
            return self._notify(message, 'danger')
        message = _(
            "Connected to %(tenant)s on the %(plan)s plan (%(state)s). Shop: %(shop)s",
            tenant=tenant.get('name') or '', plan=(tenant.get('plan') or {}).get('name') or '',
            state=tenant.get('subscription_state') or '', shop=self.last_shop_url or '—')
        return self._notify(message)

    def action_sync_now(self):
        self.ensure_one()
        try:
            stats = self.sync_all()
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            self.sudo().write({'last_error': message})
            self._send_heartbeat_safely(message)
            return self._notify(message, 'danger')
        return self._notify(_(
            "Catalogue synced: %(stores)s store(s), %(products)s product(s), "
            "%(pricelists)s price list(s), %(customers)s customer(s).",
            **stats))

    def action_poll_orders(self):
        self.ensure_one()
        try:
            result = self.poll_orders()
            self.push_order_statuses()
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            self.sudo().write({'last_error': message})
            return self._notify(message, 'danger')
        return self._notify(_(
            "Order poll finished: %(imported)s imported, %(rejected)s rejected.",
            **result))

    def action_open_shop(self):
        self.ensure_one()
        if not self.last_shop_url:
            self.action_test_connection()
        return {
            'type': 'ir.actions.act_url',
            'url': self.last_shop_url or (self.base_url or '').rstrip('/'),
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Catalogue snapshot
    # ------------------------------------------------------------------
    def _pulse_warehouses(self):
        self.ensure_one()
        company = self.company_id
        Warehouse = self.env['stock.warehouse'].sudo().with_company(company)
        if self.warehouse_ids:
            warehouses = self.warehouse_ids.filtered(lambda w: w.company_id == company)
        else:
            warehouses = Warehouse.search([('company_id', '=', company.id)], order='sequence, id')
        return warehouses.sorted(key=lambda w: (w.sequence, w.id))

    @api.model
    def _pulse_tax_amount(self, tax):
        if tax.amount_type == 'group':
            if 'children_tax_ids' in tax._fields:
                return sum(self._pulse_tax_amount(child) for child in tax.children_tax_ids)
            return 0.0
        if tax.amount_type == 'percent':
            return float(tax.amount or 0.0)
        return 0.0

    def _pulse_product_tax_info(self, product, company):
        taxes = product.with_company(company).taxes_id

        def flatten(records):
            for tax in records:
                if tax.amount_type == 'group':
                    if 'children_tax_ids' in tax._fields:
                        yield from flatten(tax.children_tax_ids)
                else:
                    yield tax

        flat = list(flatten(taxes))
        percent = sum(float(t.amount or 0.0) for t in flat if t.amount_type == 'percent')
        included = any(bool(t.price_include) for t in flat)
        return self._pulse_money(percent), included

    @api.model
    def _pulse_optional(self, record, field_name, default=''):
        if field_name in record._fields:
            value = record[field_name]
            return value if value not in (False, None) else default
        return default

    def _pulse_product_payload(self, product, company, warehouses, stock_by_wh):
        tracked = bool(product.is_storable)
        template = product.product_tmpl_id
        brand = self._pulse_optional(template, 'vuma_brand', '')
        pack_size = ''
        if 'vuma_pack_size_id' in product._fields and product.vuma_pack_size_id:
            pack_size = product.vuma_pack_size_id.name or ''
        elif 'vuma_pack_line_ids' in template._fields and template.vuma_pack_line_ids:
            first_pack = template.vuma_pack_line_ids.sorted(lambda l: (l.sequence, l.id))[:1]
            pack_size = first_pack.name or ''
        category = product.categ_id.complete_name or product.categ_id.name or ''
        stock = []
        if tracked:
            for warehouse in warehouses:
                stock.append({
                    'store_external_id': str(warehouse.id),
                    'qty': float(stock_by_wh.get((product.id, warehouse.id), 0.0)),
                })
        image_url = ''
        public_base = (self.public_base_url or '').strip().rstrip('/')
        if public_base:
            image_url = '%s/web/image/product.product/%s/image_512' % (public_base, product.id)
        description = re.sub(r'<[^>]+>', ' ', product.description_sale or '')
        description = re.sub(r'\s+', ' ', description).strip()[:1000]
        tax_percent, tax_included = self._pulse_product_tax_info(product, company)
        return {
            'external_id': str(product.id),
            'template_external_id': str(template.id),
            'sku': product.default_code or '',
            'barcode': product.barcode or '',
            'name': product.name or template.name or '',
            'description': description,
            'category': category,
            'brand': brand,
            'pack_size': pack_size,
            'uom': product.uom_id.name or 'Unit',
            'list_price': self._pulse_money(product.with_company(company).list_price),
            'tax_percent': tax_percent,
            'tax_included': 1 if tax_included else 0,
            'image_url': image_url,
            'stock_tracked': 1 if tracked else 0,
            'active': True,
            'sort_order': product.id,
            'stock': stock,
        }

    def _pulse_pricelist_items(self, pricelist, products, company):
        now = fields.Datetime.now()
        active_items = []
        for item in pricelist.item_ids:
            if item.date_start and item.date_start > now:
                continue
            if item.date_end and item.date_end < now:
                continue
            active_items.append(item)
        supported = True
        for item in active_items:
            if item.compute_price == 'fixed':
                continue
            if item.compute_price == 'discount' and item.base == 'list_price':
                continue
            supported = False
            break
        items_out = []
        if not supported:
            # Formula, cost-based or chained price lists are resolved to the
            # final price per variant by Odoo so the shop price always matches.
            for index, product in enumerate(products, start=1):
                price = pricelist.with_company(company)._get_product_price(
                    product, 1.0, currency=pricelist.currency_id)
                items_out.append({
                    'applied_on': 'variant',
                    'product_external_id': str(product.id),
                    'min_quantity': 0.0,
                    'compute_price': 'fixed',
                    'fixed_price': self._pulse_money(price),
                    'sequence': index,
                    'label': 'Resolved from %s' % (pricelist.name or ''),
                })
            return items_out
        for index, item in enumerate(active_items, start=1):
            applied = APPLIED_ON_MAP.get(item.applied_on, 'global')
            rule = {
                'applied_on': applied,
                'min_quantity': float(item.min_quantity or 0.0),
                'sequence': index,
                'label': item.name or '',
            }
            if applied == 'category':
                rule['category_external_id'] = item.categ_id.complete_name or item.categ_id.name or ''
            elif applied == 'product':
                rule['product_external_id'] = str(item.product_tmpl_id.id) if item.product_tmpl_id else ''
            elif applied == 'variant':
                rule['product_external_id'] = str(item.product_id.id) if item.product_id else ''
            if item.compute_price == 'fixed':
                rule['compute_price'] = 'fixed'
                rule['fixed_price'] = self._pulse_money(item.fixed_price)
            else:
                rule['compute_price'] = 'percentage'
                rule['discount_percent'] = float(item.price_discount or 0.0)
            items_out.append(rule)
        return items_out

    def sync_catalog(self):
        """Push stores, price lists, products and per-store free stock."""
        self.ensure_one()
        company = self.company_id
        warehouses = self._pulse_warehouses()
        stores = []
        for index, warehouse in enumerate(warehouses, start=1):
            partner = warehouse.partner_id
            stores.append({
                'external_id': str(warehouse.id),
                'code': warehouse.code or '',
                'name': warehouse.name or '',
                'city': (partner.city if partner else '') or company.city or '',
                'address': ', '.join(filter(None, [
                    (partner.street if partner else '') or company.street or '',
                    (partner.street2 if partner else '') or '',
                    (partner.city if partner else '') or company.city or '',
                ])),
                'phone': (partner.phone if partner else '') or company.phone or '',
                'active': True,
                'sort_order': index * 10,
            })

        Product = self.env['product.product'].sudo().with_company(company)
        products = Product.search([
            ('sale_ok', '=', True),
            ('company_id', 'in', [company.id, False]),
        ], order='id')
        if 'vuma_loyalty_redemption_product' in products._fields:
            products = products.filtered(lambda p: not p.vuma_loyalty_redemption_product)

        stock_by_wh = {}
        for warehouse in warehouses:
            for product in products.with_context(warehouse_id=warehouse.id):
                stock_by_wh[(product.id, warehouse.id)] = max(0.0, float(product.free_qty or 0.0))

        product_payload = [
            self._pulse_product_payload(product, company, warehouses, stock_by_wh)
            for product in products
        ]

        Pricelist = self.env['product.pricelist'].sudo().with_company(company)
        pricelists = Pricelist.search([
            '|', ('company_id', '=', company.id), ('company_id', '=', False),
            ('active', '=', True),
        ], order='id')
        pricelist_payload = []
        for pricelist in pricelists:
            pricelist_payload.append({
                'external_id': str(pricelist.id),
                'name': pricelist.name or '',
                'currency': pricelist.currency_id.name or company.currency_id.name or 'ZAR',
                'active': True,
                'items': self._pulse_pricelist_items(pricelist, products, company),
            })

        result = self._pulse_request('POST', '/api/v1/sync/catalog', payload={
            'stores': stores,
            'pricelists': pricelist_payload,
            'products': product_payload,
        }).get('result') or {}
        self.sudo().write({'last_catalog_sync_at': fields.Datetime.now()})
        return result

    # ------------------------------------------------------------------
    # Customers and outstanding balances
    # ------------------------------------------------------------------
    def _pulse_outstanding(self, partner):
        self.ensure_one()
        company = self.company_id
        moves = self.env['account.move'].sudo().search([
            ('commercial_partner_id', '=', partner.commercial_partner_id.id),
            ('company_id', '=', company.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
        ])
        return self._pulse_money(sum(moves.mapped('amount_residual_signed')))

    def _pulse_partner_credit(self, partner):
        """Credit limit and exposure exactly as Vuma's own order check sees it."""
        self.ensure_one()
        partner = partner.sudo().with_company(self.company_id)
        if 'vuma_group_credit_limit' in partner._fields:
            limit = float(partner.vuma_group_credit_limit or 0.0) or float(partner.credit_limit or 0.0)
        else:
            limit = float(partner.credit_limit or 0.0)
        if 'vuma_group_exposure' in partner._fields:
            exposure = float(partner.vuma_group_exposure or 0.0)
        else:
            exposure = self._pulse_outstanding(partner)
        return max(0.0, limit), self._pulse_money(exposure)

    def _pulse_partner_on_hold(self, partner):
        self.ensure_one()
        partner = partner.sudo().with_company(self.company_id)
        if 'vuma_credit_hold' in partner._fields:
            return bool(partner.vuma_credit_hold)
        return False

    def _pulse_customer_payload(self, partner, active=True):
        self.ensure_one()
        company = self.company_id
        partner = partner.sudo().with_company(company)
        pricelist = partner.property_product_pricelist
        code = ''
        for field_name in ('vuma_debtor_number', 'vuma_account_code'):
            if field_name in partner._fields and partner[field_name]:
                code = str(partner[field_name])
                break
        if not code:
            code = partner.ref or ''
        credit_limit, outstanding_balance = self._pulse_partner_credit(partner)
        return {
            'external_id': str(partner.id),
            'code': code or '',
            'name': partner.name or '',
            'email': partner.email or '',
            'phone': partner.phone or self._pulse_optional(partner, 'mobile', '') or '',
            'address_street': ' '.join(filter(None, [
                partner.street or '', partner.street2 or '',
                self._pulse_optional(partner, 'vuma_building_name', ''),
                self._pulse_optional(partner, 'vuma_unit_number', ''),
            ])).strip(),
            'address_city': partner.city or '',
            'address_province': partner.state_id.name or '',
            'address_postal_code': partner.zip or '',
            'delivery_instructions': self._pulse_optional(partner, 'vuma_delivery_instructions', ''),
            'payment_mode': partner.vuma_pulse_payment_mode or 'account',
            'pricelist_external_id': str(pricelist.id) if pricelist else '',
            'credit_limit': credit_limit,
            'outstanding_balance': outstanding_balance,
            'on_hold': 1 if self._pulse_partner_on_hold(partner) else 0,
            'active': 1 if active else 0,
        }

    def sync_customers(self):
        """Push enabled customers (including newly disabled ones)."""
        self.ensure_one()
        company = self.company_id
        Partner = self.env['res.partner'].sudo().with_company(company).with_context(active_test=False)
        enabled = Partner.search([('vuma_pulse_enabled', '=', True)], order='id')
        disabled = Partner.search([
            ('vuma_pulse_last_synced', '!=', False),
            ('vuma_pulse_enabled', '=', False),
        ], order='id')
        payload = []
        active_ids = []
        disabled_ids = []
        for partner in enabled:
            payload.append(self._pulse_customer_payload(partner, active=partner.active))
            active_ids.append(partner.id)
            if not partner.active:
                disabled_ids.append(partner.id)
        for partner in disabled:
            payload.append(self._pulse_customer_payload(partner, active=False))
            disabled_ids.append(partner.id)
        result = self._pulse_request('POST', '/api/v1/sync/customers', payload={
            'customers': payload,
        }).get('result') or {}
        now = fields.Datetime.now()
        for partner_id in active_ids:
            partner = self.env['res.partner'].sudo().browse(partner_id).exists()
            if partner:
                partner.write({'vuma_pulse_last_synced': now})
        for partner_id in disabled_ids:
            partner = self.env['res.partner'].sudo().browse(partner_id).exists()
            if partner:
                partner.write({'vuma_pulse_last_synced': False})
        return result

    # ------------------------------------------------------------------
    # Full sync
    # ------------------------------------------------------------------
    def sync_all(self):
        self.ensure_one()
        tenant = self.get_tenant_info()
        self._apply_tenant_info(tenant)
        catalog = self.sync_catalog()
        customers = self.sync_customers()
        stats = {
            'stores': catalog.get('active_stores', catalog.get('stores', 0)),
            'products': catalog.get('active_products', catalog.get('products', 0)),
            'pricelists': catalog.get('pricelists', 0),
            'customers': customers.get('active_customers', customers.get('customers', 0)),
        }
        self.sudo().write({
            'last_stats': _(
                "%(stores)s store(s) · %(products)s product(s) · %(pricelists)s price list(s) · customers %(customers)s",
                **stats),
            'last_error': False,
        })
        self._send_heartbeat_safely('')
        return stats

    # ------------------------------------------------------------------
    # Orders: pull, import, acknowledge, status push
    # ------------------------------------------------------------------
    def _ack_pulse_order(self, pulse_order_id, status, external_order_ref='', message=''):
        return self._pulse_request(
            'POST', '/api/v1/orders/%s/ack' % int(pulse_order_id),
            payload={
                'status': status,
                'external_order_ref': external_order_ref or '',
                'message': message or '',
            }).get('order') or {}

    def _ack_pulse_order_safely(self, pulse_order_id, status, external_order_ref='', message=''):
        try:
            return self._ack_pulse_order(pulse_order_id, status, external_order_ref, message)
        except Exception as exc:  # noqa: BLE001
            _logger.warning("Vuma Pulse order %s ack (%s) failed: %s", pulse_order_id, status, exc)
            self.sudo().write({'last_error': str(exc)[:1000]})
            return None

    def _pulse_partner(self, company, payload):
        try:
            partner_id = int(payload.get('customer_external_id'))
        except (TypeError, ValueError):
            raise PulseOrderRejected(_("The customer reference is missing."))
        partner = self.env['res.partner'].sudo().with_company(company).browse(partner_id).exists()
        if not partner:
            raise PulseOrderRejected(_("The customer no longer exists in Vuma Retail."))
        if partner.company_id and partner.company_id != company:
            raise PulseOrderRejected(_("The customer belongs to another company in Vuma Retail."))
        if not partner.active:
            raise PulseOrderRejected(_("The customer is archived in Vuma Retail."))
        return partner

    def _pulse_warehouse(self, company, payload):
        try:
            warehouse_id = int(payload.get('store_external_id'))
        except (TypeError, ValueError):
            raise PulseOrderRejected(_("The store reference is missing."))
        warehouse = self.env['stock.warehouse'].sudo().with_company(company).browse(warehouse_id).exists()
        if not warehouse or warehouse.company_id != company:
            raise PulseOrderRejected(_("The selected store does not exist in this Vuma Retail company."))
        return warehouse

    def _import_pulse_order(self, payload):
        """Create and confirm one Vuma Retail sales order from a Pulse payload.

        Raises :class:`PulseOrderRejected` for business refusals so the order is
        acknowledged as rejected with a clear reason for the customer. Any
        created order is rolled back by the caller's savepoint.
        """
        self.ensure_one()
        company = self.company_id
        pulse_id = str(payload.get('id') or '')
        if not pulse_id:
            raise PulseOrderRejected(_("The order id is missing."))
        Order = self.env['sale.order'].sudo().with_company(company).with_context(
            allowed_company_ids=[company.id])
        existing = Order.search([
            ('vuma_pulse_order_id', '=', pulse_id),
            ('company_id', '=', company.id),
        ], limit=1)
        if existing:
            return existing

        partner = self._pulse_partner(company, payload)
        warehouse = self._pulse_warehouse(company, payload)
        payment_mode = payload.get('payment_mode') or 'account'
        if payment_mode not in ('account', 'cod'):
            raise PulseOrderRejected(_("Unknown payment method on the order."))
        if self._pulse_partner_on_hold(partner):
            raise PulseOrderRejected(_(
                "The customer's account is on credit hold. The order cannot be accepted until "
                "the account is settled."))

        pricelist = partner.property_product_pricelist
        order_lines = []
        for line in payload.get('lines') or []:
            try:
                product_id = int(line.get('product_external_id'))
                qty = float(line.get('qty') or 0.0)
            except (TypeError, ValueError):
                raise PulseOrderRejected(_("An order line has an invalid product or quantity."))
            if qty <= 0:
                raise PulseOrderRejected(_("An order line has a zero quantity."))
            product = self.env['product.product'].sudo().with_company(company).browse(product_id).exists()
            if not product:
                raise PulseOrderRejected(_(
                    "Product '%(name)s' no longer exists in Vuma Retail.",
                    name=line.get('name') or line.get('sku') or product_id))
            if product.company_id and product.company_id != company:
                raise PulseOrderRejected(_(
                    "Product '%(name)s' belongs to another company in Vuma Retail.",
                    name=product.display_name))
            if not product.active or not product.sale_ok:
                raise PulseOrderRejected(_(
                    "Product '%(name)s' is no longer available for sale.",
                    name=product.display_name))
            if product.is_storable:
                free_qty = float(product.with_context(warehouse_id=warehouse.id).free_qty or 0.0)
                if qty > free_qty + 1e-6:
                    if free_qty <= 0:
                        raise PulseOrderRejected(_(
                            "'%(name)s' is out of stock at %(store)s.",
                            name=product.display_name, store=warehouse.name))
                    raise PulseOrderRejected(_(
                        "Only %(available)g of '%(name)s' is in stock at %(store)s (ordered %(qty)g).",
                        available=free_qty, name=product.display_name,
                        store=warehouse.name, qty=qty))
            sent_price = self._pulse_money(line.get('unit_price') or 0.0)
            if pricelist:
                expected_price = self._pulse_money(pricelist.with_company(company)._get_product_price(
                    product, qty, currency=pricelist.currency_id))
            else:
                expected_price = self._pulse_money(product.with_company(company).list_price)
            if abs(expected_price - sent_price) > 0.01:
                raise PulseOrderRejected(_(
                    "The price of '%(name)s' changed from %(old).2f to %(new).2f in Vuma Retail. "
                    "Please refresh the shop catalogue and place the order again.",
                    name=product.display_name, old=sent_price, new=expected_price))
            order_lines.append((0, 0, {
                'product_id': product.id,
                'name': product.display_name,
                'product_uom_qty': qty,
                'price_unit': sent_price,
            }))
        if not order_lines:
            raise PulseOrderRejected(_("The order has no lines."))

        if payment_mode == 'account':
            credit_limit, outstanding = self._pulse_partner_credit(partner)
            if credit_limit > 0:
                total = float(payload.get('total') or 0.0)
                if outstanding + total > credit_limit + 0.005:
                    raise PulseOrderRejected(_(
                        "The order total of %(currency)s %(total).2f exceeds the customer's "
                        "available credit of %(currency)s %(available).2f (credit limit "
                        "%(currency)s %(limit).2f, outstanding %(currency)s %(outstanding).2f).",
                        currency=payload.get('currency') or company.currency_id.name or '',
                        total=total, available=max(0.0, credit_limit - outstanding),
                        limit=credit_limit, outstanding=outstanding))

        fulfilment = payload.get('fulfilment') or 'pickup'
        payment_label = _("Cash on Delivery") if payment_mode == 'cod' else _("On Account")
        fulfilment_label = _("Delivery") if fulfilment == 'delivery' else _("Pickup from %s", warehouse.name)
        note_lines = [
            _("Vuma Pulse order %s", payload.get('order_number') or pulse_id),
            _("Payment: %s", payment_label),
            _("Fulfilment: %s", fulfilment_label),
        ]
        if payload.get('delivery_address'):
            note_lines.append(_("Delivery address: %s", payload.get('delivery_address')))
        if payload.get('customer_note'):
            note_lines.append(_("Customer note: %s", payload.get('customer_note')))

        vals = {
            'partner_id': partner.id,
            'company_id': company.id,
            'warehouse_id': warehouse.id,
            'origin': _("Vuma Pulse %s", payload.get('order_number') or pulse_id),
            'client_order_ref': payload.get('order_number') or False,
            'note': '\n'.join(note_lines),
            'order_line': order_lines,
            'vuma_pulse_order_id': pulse_id,
            'vuma_pulse_payment_mode': payment_mode,
        }
        if pricelist:
            vals['pricelist_id'] = pricelist.id
        if payment_mode == 'cod' and self.cod_payment_term_id:
            vals['payment_term_id'] = self.cod_payment_term_id.id
        order = Order.create(vals)

        # The customer agreed to the Pulse total; refuse rather than invoice a
        # different amount if Vuma Retail's taxes or rounding disagree.
        sent_total = self._pulse_money(payload.get('total') or 0.0)
        if abs((order.amount_total or 0.0) - sent_total) > 0.05:
            raise PulseOrderRejected(_(
                "The order total changed from %(old).2f to %(new).2f in Vuma Retail. "
                "Please contact the customer before accepting it.",
                old=sent_total, new=order.amount_total or 0.0))

        order.action_confirm()
        return order

    def poll_orders(self):
        """Pull pending Pulse orders and import them into Vuma Retail."""
        self.ensure_one()
        response = self._pulse_request('GET', '/api/v1/orders/pending', params={'limit': 50})
        orders = response.get('orders') or []
        imported = rejected = 0
        for payload in orders:
            pulse_id = payload.get('id')
            if not pulse_id:
                continue
            try:
                with self.env.cr.savepoint():
                    order = self._import_pulse_order(payload)
            except PulseOrderRejected as exc:
                self._ack_pulse_order_safely(pulse_id, 'rejected', message=str(exc))
                rejected += 1
                continue
            except Exception as exc:  # noqa: BLE001
                _logger.exception("Vuma Pulse order %s could not be imported", pulse_id)
                self._ack_pulse_order_safely(
                    pulse_id, 'rejected',
                    message=_("Vuma Retail could not import this order: %s", exc))
                rejected += 1
                continue
            try:
                self._ack_pulse_order(pulse_id, 'imported', external_order_ref=order.name or '')
                imported += 1
            except Exception as exc:  # noqa: BLE001
                _logger.warning(
                    "Vuma Pulse order %s was imported as %s but could not be acknowledged: %s",
                    pulse_id, order.name, exc)
                self.sudo().write({'last_error': str(exc)[:1000]})
                imported += 1
        self.sudo().write({'last_order_poll_at': fields.Datetime.now()})
        return {'imported': imported, 'rejected': rejected, 'pending': len(orders)}

    def _pulse_status_for_order(self, order):
        if order.state == 'cancel':
            return 'cancelled', _("Order cancelled by the supplier.")
        if order.state != 'sale':
            return None, ''
        posted_invoices = order.invoice_ids.filtered(
            lambda m: m.state == 'posted' and m.move_type == 'out_invoice')
        if posted_invoices:
            return 'invoiced', _("Invoiced as %s.", posted_invoices[0].name)
        pickings = order.picking_ids.filtered(lambda p: p.state != 'cancel')
        if pickings and all(p.state == 'done' for p in pickings):
            return 'delivered', _("Order delivered.")
        return 'confirmed', _("Order confirmed by the supplier.")

    def push_order_statuses(self):
        """Push changed sales order statuses back to the customer's timeline."""
        self.ensure_one()
        company = self.company_id
        orders = self.env['sale.order'].sudo().with_company(company).search([
            ('company_id', '=', company.id),
            ('vuma_pulse_order_id', '!=', False),
            ('state', 'in', ['sale', 'cancel']),
        ])
        updates = []
        for order in orders:
            status, message = self._pulse_status_for_order(order)
            if not status or status == (order.vuma_pulse_last_status or ''):
                continue
            try:
                pulse_order_id = int(order.vuma_pulse_order_id)
            except (TypeError, ValueError):
                continue
            updates.append({
                'order_id': pulse_order_id,
                'status': status,
                'message': message,
                '_order': order,
            })
        if not updates:
            return {'updated': 0}
        payload = [
            {'order_id': item['order_id'], 'status': item['status'], 'message': item['message']}
            for item in updates
        ]
        result = self._pulse_request('POST', '/api/v1/orders/status', payload={'updates': payload})
        for item in updates:
            item['_order'].sudo().write({'vuma_pulse_last_status': item['status']})
        return {'updated': result.get('updated', 0), 'pushed': len(updates)}

    # ------------------------------------------------------------------
    # Scheduled job
    # ------------------------------------------------------------------
    @api.model
    def _cron_vuma_pulse_sync(self):
        connections = self.sudo().search([('auto_sync', '=', True)])
        for connection in connections:
            for step in ('sync_all', 'poll_orders', 'push_order_statuses'):
                try:
                    with self.env.cr.savepoint():
                        getattr(connection, step)()
                except Exception as exc:  # noqa: BLE001
                    _logger.exception("Vuma Pulse %s failed for %s", step, connection.name)
                    message = str(exc)
                    connection.sudo().write({'last_error': message[:1000]})
                    if step == 'sync_all':
                        connection._send_heartbeat_safely(message)
        return True
