# -*- coding: utf-8 -*-
"""Offline-first JSON API for the Vuma Retail Android app.

The app is intentionally read-mostly.  It downloads a working set of products,
prices, stock, customers and open documents, then keeps working without a
connection.  The only write from the tablet is a quotation request, which is
queued with a client UUID and replayed idempotently by
``vuma.mobile.order``.
"""
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal

from odoo import _, api, fields, http
from odoo.exceptions import AccessDenied, AccessError, UserError, ValidationError
from odoo.http import Response, request
from odoo.http.session import authenticate, logout, save_session
from odoo.modules.registry import Registry

_logger = logging.getLogger(__name__)

API_VERSION = 1
MAX_PAGE_SIZE = 500
DEFAULT_PAGE_SIZE = 200


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.decode(errors="ignore")
    return str(value)


def _json(data, status=200):
    return Response(
        json.dumps(data, default=_json_default, ensure_ascii=False),
        status=status,
        content_type="application/json; charset=utf-8",
        headers=[
            ("Cache-Control", "no-store, no-cache, must-revalidate"),
            ("Pragma", "no-cache"),
        ],
    )


def _number(value):
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class VumaMobileApi(http.Controller):
    # --------------------------------------------------------------- helpers
    def _payload(self):
        """Read a JSON or form body without depending on the route type."""
        if "application/json" in (request.httprequest.content_type or ""):
            raw = request.httprequest.get_data(as_text=True) or "{}"
            try:
                data = json.loads(raw)
                return data if isinstance(data, dict) else {}
            except ValueError:
                return {}
        return {key: value for key, value in request.params.items()}

    def _require_user(self):
        """Return an error response when the session is not authenticated."""
        if request.env.user._is_public():
            return _json({
                "ok": False,
                "error": "Not authenticated. Sign in again.",
                "auth_expired": True,
            }, 401)
        if not request.env.user.has_group("base.group_user"):
            return _json({"ok": False, "error": "Internal users only."}, 403)
        return None

    def _companies(self):
        return request.env.companies or request.env.company

    def _company_ids(self):
        return self._companies().ids

    def _currency(self, company=None):
        company = company or request.env.company
        currency = company.currency_id
        return {
            "id": currency.id,
            "name": currency.name,
            "symbol": currency.symbol,
            "position": currency.position,
            "decimal_places": currency.decimal_places,
        }

    def _company_payload(self):
        result = []
        for company in self._companies():
            result.append({
                "id": company.id,
                "name": company.name,
                "currency": self._currency(company),
                "logo_url": self._image_url(
                    "res.company", company.id, "logo", 128),
            })
        return result

    def _image_url(self, model, record_id, field_name, size=256):
        ICP = request.env["ir.config_parameter"].sudo()
        base = (ICP.get_str("web.base.url") or "").rstrip("/")
        path = "/web/image/%s/%s/%s_%s" % (
            model, record_id, field_name, size)
        return (base + path) if base else path

    def _warehouses(self):
        warehouses = request.env["stock.warehouse"].sudo().search([
            ("company_id", "in", self._company_ids()),
        ], order="company_id, name")
        return [{
            "id": warehouse.id,
            "name": warehouse.name,
            "code": warehouse.code,
            "company_id": warehouse.company_id.id,
            "company_name": warehouse.company_id.name,
        } for warehouse in warehouses]

    def _price_lists(self):
        lists = request.env["vuma.price.list"].sudo().search(
            [("active", "=", True)], order="sequence, id")
        return [{
            "id": price_list.id,
            "name": price_list.name,
            "code": price_list.code or "",
            "intercompany": price_list.intercompany,
        } for price_list in lists]

    def _user_payload(self):
        user = request.env.user
        groups = {
            "sales_rep": user.has_group(
                "vuma_retail_ops.group_vuma_sales_rep"),
            "driver": user.has_group("vuma_retail_ops.group_vuma_driver"),
            "ops_manager": user.has_group(
                "vuma_retail_ops.group_vuma_ops_manager"),
            "owner": user.has_group("vuma_retail_ops.group_vuma_owner"),
            "admin": user.has_group("base.group_system"),
            "sales_user": user.has_group(
                "sales_team.group_sale_salesman_all_leads"),
        }
        return {
            "id": user.id,
            "name": user.name,
            "login": user.login,
            "email": user.email or "",
            "company_id": request.env.company.id,
            "company_name": user.company_id.name if hasattr(user, "company_id") else "",
            "groups": groups,
            "can_order": any((
                groups["sales_rep"], groups["ops_manager"], groups["owner"],
                groups["admin"], groups["sales_user"],
            )),
        }

    def _permissions(self):
        user = request.env.user
        return {
            "can_order": any((
                user.has_group("vuma_retail_ops.group_vuma_sales_rep"),
                user.has_group("vuma_retail_ops.group_vuma_ops_manager"),
                user.has_group("vuma_retail_ops.group_vuma_owner"),
                user.has_group("base.group_system"),
                user.has_group("sales_team.group_sale_salesman_all_leads"),
            )),
            "is_manager": any((
                user.has_group("vuma_retail_ops.group_vuma_ops_manager"),
                user.has_group("vuma_retail_ops.group_vuma_owner"),
                user.has_group("base.group_system"),
            )),
        }

    def _since_domain(self, model, modified_since):
        if not modified_since:
            return []
        try:
            parsed = fields.Datetime.to_datetime(modified_since)
        except (TypeError, ValueError):
            return []
        if not parsed:
            return []
        return [("write_date", ">", parsed)]

    def _paging(self, model, domain, offset, limit, order, modified_since=None):
        offset = max(0, _int(offset))
        limit = min(MAX_PAGE_SIZE, max(1, _int(limit, DEFAULT_PAGE_SIZE)))
        domain = list(domain) + self._since_domain(model, modified_since)
        total = model.search_count(domain)
        records = model.search(domain, offset=offset, limit=limit, order=order)
        return records, {
            "offset": offset,
            "limit": limit,
            "returned": len(records),
            "total": total,
            "has_more": offset + len(records) < total,
            "modified_since": modified_since or "",
        }

    # ------------------------------------------------------------------ auth
    @http.route("/vuma/mobile/health", type="http", auth="none",
                methods=["GET"], csrf=False, save_session=False)
    def health(self, **kwargs):
        return _json({
            "ok": True,
            "app": "vuma_mobile",
            "api_version": API_VERSION,
            "server_time": fields.Datetime.now(),
        })

    @http.route("/vuma/mobile/login", type="http", auth="none",
                methods=["POST"], csrf=False, save_session=True)
    def login(self, **kwargs):
        payload = self._payload()
        db = (payload.get("db") or request.db or "").strip()
        login = (payload.get("login") or "").strip()
        password = payload.get("password") or ""
        if not db or not login or not password:
            return _json({
                "ok": False,
                "error": _("Database, username and password are required."),
            }, 400)

        try:
            registry = request.registry if request.db == db else Registry(db)
        except Exception:  # noqa: BLE001 - invalid database name
            return _json({
                "ok": False,
                "error": _("The database could not be found."),
            }, 404)

        with registry.cursor() as cr:
            env = api.Environment(cr, None, {})
            try:
                auth_info = authenticate(request.session, env, {
                    "login": login,
                    "password": password,
                    "type": "password",
                })
            except (AccessDenied, AccessError, UserError):
                request.session.uid = None
                return _json({
                    "ok": False,
                    "error": _("Invalid username or password."),
                }, 401)
            except Exception:  # noqa: BLE001 - keep login errors generic
                _logger.exception("Vuma mobile login failed")
                request.session.uid = None
                return _json({
                    "ok": False,
                    "error": _("Login could not be completed."),
                }, 401)

            if auth_info.get("uid") != request.session.uid:
                return _json({
                    "ok": False,
                    "mfa_required": True,
                    "error": _(
                        "This account uses multi-factor authentication. "
                        "Sign in through the Odoo web app first."),
                }, 401)

            request.session.db = db
            save_session(request, env)
            user = env["res.users"].sudo().browse(request.session.uid)
            if not user.exists():
                return _json({
                    "ok": False,
                    "error": _("The user record no longer exists."),
                }, 401)
            company = user.company_id or env.company
            return _json({
                "ok": True,
                "api_version": API_VERSION,
                "db": db,
                "user": {
                    "id": user.id,
                    "name": user.name,
                    "login": user.login,
                    "email": user.email or "",
                },
                "company": {
                    "id": company.id,
                    "name": company.name,
                    "currency": self._currency(company),
                },
                "web_base": env["ir.config_parameter"].sudo().get_str(
                    "web.base.url") or "",
            })

    @http.route("/vuma/mobile/logout", type="http", auth="none",
                methods=["POST"], csrf=False)
    def logout(self, **kwargs):
        logout(request.session, keep_db=True)
        return _json({"ok": True})

    # -------------------------------------------------------------- metadata
    @http.route("/vuma/mobile/bootstrap", type="http", auth="public",
                methods=["GET"], csrf=False)
    def bootstrap(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        Product = request.env["product.template"].sudo()
        Customer = request.env["res.partner"].sudo()
        company_ids = self._company_ids()
        product_domain = [
            ("sale_ok", "=", True),
            ("active", "=", True),
            "|", ("company_id", "=", False), ("company_id", "in", company_ids),
        ]
        customer_domain = [
            ("customer_rank", ">", 0),
            ("active", "=", True),
            "|", ("company_id", "=", False), ("company_id", "in", company_ids),
        ]
        ICP = request.env["ir.config_parameter"].sudo()
        return _json({
            "ok": True,
            "api_version": API_VERSION,
            "server_time": fields.Datetime.now(),
            "web_base": ICP.get_str("web.base.url") or "",
            "user": self._user_payload(),
            "companies": self._company_payload(),
            "warehouses": self._warehouses(),
            "price_lists": self._price_lists(),
            "permissions": self._permissions(),
            "counts": {
                "products": Product.search_count(product_domain),
                "customers": Customer.search_count(customer_domain),
            },
        })

    # -------------------------------------------------------------- products
    @http.route("/vuma/mobile/products", type="http", auth="public",
                methods=["GET"], csrf=False)
    def products(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        Product = request.env["product.template"].sudo()
        company_ids = self._company_ids()
        domain = [
            ("sale_ok", "=", True),
            ("active", "=", True),
            "|", ("company_id", "=", False), ("company_id", "in", company_ids),
        ]
        templates, paging = self._paging(
            Product, domain, kwargs.get("offset"), kwargs.get("limit"),
            "name, id", kwargs.get("modified_since"))
        variants = templates.mapped("product_variant_ids")
        packs = templates.mapped("vuma_pack_line_ids")
        prices = templates.mapped("vuma_price_line_ids")
        stock = request.env["stock.quant"].sudo().search([
            ("product_id", "in", variants.ids),
            ("location_id.usage", "=", "internal"),
            ("company_id", "in", company_ids),
        ])
        stock_by_variant = {}
        for quant in stock:
            bucket = stock_by_variant.setdefault(quant.product_id.id, {})
            company = quant.company_id
            warehouse = quant.location_id.warehouse_id
            company_row = bucket.setdefault(("company", company.id), {
                "company_id": company.id,
                "company_name": company.name,
                "quantity": 0.0,
                "reserved": 0.0,
            })
            company_row["quantity"] += _number(quant.quantity)
            company_row["reserved"] += _number(quant.reserved_quantity)
            if warehouse:
                warehouse_row = bucket.setdefault(
                    ("warehouse", warehouse.id), {
                        "warehouse_id": warehouse.id,
                        "warehouse_name": warehouse.name,
                        "company_id": company.id,
                        "company_name": company.name,
                        "quantity": 0.0,
                        "reserved": 0.0,
                    })
                warehouse_row["quantity"] += _number(quant.quantity)
                warehouse_row["reserved"] += _number(quant.reserved_quantity)

        def stock_rows(variant):
            bucket = stock_by_variant.get(variant.id, {})
            company_rows = [
                value for key, value in bucket.items()
                if key and key[0] == "company"
            ]
            warehouse_rows = [
                value for key, value in bucket.items()
                if key and key[0] == "warehouse"
            ]
            return company_rows, warehouse_rows

        def tax_rate(template):
            taxes = template.taxes_id.filtered(
                lambda tax: not tax.company_id
                or tax.company_id.id in company_ids)
            if not taxes or not template.list_price:
                return 0.0
            computed = taxes.compute_all(
                template.list_price, template.currency_id, 1.0,
                product=template.product_variant_id)
            return max(
                0.0,
                (computed["total_included"] - computed["total_excluded"])
                / template.list_price,
            )

        pack_by_variant = {}
        for pack in packs:
            for variant in pack.product_ids:
                pack_by_variant.setdefault(variant.id, pack)

        products_payload = []
        for template in templates:
            rate = tax_rate(template)
            template_variants = []
            for variant in template.product_variant_ids:
                company_rows, warehouse_rows = stock_rows(variant)
                pack = pack_by_variant.get(variant.id)
                price_ex = _number(variant.lst_price)
                template_variants.append({
                    "id": variant.id,
                    "name": variant.display_name,
                    "barcode": variant.barcode or "",
                    "pack_line_id": pack.id if pack else None,
                    "pack_name": pack.name if pack else "",
                    "units_per_pack": _number(
                        variant.vuma_units_per_pack or
                        (pack.units_per_pack if pack else 1.0)),
                    "price_ex_vat": price_ex,
                    "price_inc_vat": round(price_ex * (1.0 + rate), 2),
                    "uom": variant.uom_id.name,
                    "stock": company_rows,
                    "stock_by_warehouse": warehouse_rows,
                    "total_stock": sum(
                        row["quantity"] for row in company_rows),
                    "attributes": [
                        value.name for value in
                        variant.product_template_attribute_value_ids
                        .product_attribute_value_id
                    ],
                    "active": variant.active,
                })
            template_packs = [{
                "id": pack.id,
                "name": pack.name,
                "pack_qty": _number(pack.pack_qty),
                "pack_uom": pack.pack_uom_id.name,
                "units_per_pack": _number(pack.units_per_pack),
                "price": _number(pack.price),
                "barcode": pack.barcode or "",
                "sequence": pack.sequence,
                "product_ids": pack.product_ids.ids,
            } for pack in template.vuma_pack_line_ids]
            template_prices = [{
                "id": price.id,
                "price_list_id": price.price_list_id.id,
                "price_list_name": price.price_list_id.name,
                "price_list_code": price.price_list_id.code or "",
                "min_qty": _number(price.min_qty),
                "pack_line_id": price.pack_line_id.id or None,
                "pack_name": price.pack_line_id.name
                if price.pack_line_id else "",
                "units": _number(price.units),
                "price_ex_vat": _number(price.vuma_selling_ex_vat),
                "price_inc_vat": _number(price.vuma_selling_inc_vat),
            } for price in template.vuma_price_line_ids]
            company_stock = {}
            for variant in template_variants:
                for row in variant["stock"]:
                    company_stock.setdefault(row["company_id"], {
                        "company_id": row["company_id"],
                        "company_name": row["company_name"],
                        "quantity": 0.0,
                        "reserved": 0.0,
                    })
                    company_stock[row["company_id"]]["quantity"] += \
                        row["quantity"]
                    company_stock[row["company_id"]]["reserved"] += \
                        row["reserved"]
            products_payload.append({
                "id": template.id,
                "name": template.name,
                "code": template.default_code or "",
                "barcode": template.barcode or "",
                "category": template.categ_id.name or "",
                "department": (
                    template.vuma_department_id.name
                    if "vuma_department_id" in template._fields
                    and template.vuma_department_id else ""),
                "department_id": (
                    template.vuma_department_id.id
                    if "vuma_department_id" in template._fields
                    and template.vuma_department_id else None),
                "uom": template.uom_id.name,
                "description": template.description_sale or "",
                "image_url": self._image_url(
                    "product.template", template.id, "image"),
                "list_price": _number(template.list_price),
                "price_ex_vat": _number(template.vuma_selling_ex_vat)
                or _number(template.list_price),
                "price_inc_vat": _number(template.vuma_selling_inc_vat)
                or round(_number(template.list_price) * (1.0 + rate), 2),
                "tax_rate": rate,
                "max_discount_percent": _number(
                    template.vuma_max_discount_percent),
                "currency": template.currency_id.name,
                "sale_ok": template.sale_ok,
                "active": template.active,
                "variants": template_variants,
                "packs": template_packs,
                "prices": template_prices,
                "stock": list(company_stock.values()),
                "total_stock": sum(
                    row["quantity"] for row in company_stock.values()),
                "updated_at": template.write_date,
            })
        return _json({
            "ok": True,
            "products": products_payload,
            "paging": paging,
        })

    # ------------------------------------------------------------- customers
    @http.route("/vuma/mobile/customers", type="http", auth="public",
                methods=["GET"], csrf=False)
    def customers(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        Partner = request.env["res.partner"].sudo()
        company_ids = self._company_ids()
        domain = [
            ("customer_rank", ">", 0),
            ("active", "=", True),
            "|", ("company_id", "=", False), ("company_id", "in", company_ids),
        ]
        partners, paging = self._paging(
            Partner, domain, kwargs.get("offset"), kwargs.get("limit"),
            "name, id", kwargs.get("modified_since"))
        partner_ids = partners.ids
        today = fields.Date.context_today(request.env.user)
        cutoff = today - timedelta(days=550)

        invoices = request.env["account.move"].sudo().search([
            ("partner_id", "in", partner_ids),
            ("move_type", "in", ("out_invoice", "out_refund")),
            ("state", "=", "posted"),
            "|", ("invoice_date", ">=", cutoff),
            ("amount_residual", "!=", 0),
        ], order="invoice_date desc, id desc", limit=5000)
        orders = request.env["sale.order"].sudo().search([
            ("partner_id", "in", partner_ids),
        ], order="date_order desc, id desc", limit=2500)
        pickings = request.env["stock.picking"].sudo().search([
            ("partner_id", "in", partner_ids),
            ("state", "not in", ("done", "cancel")),
        ], order="scheduled_date, id", limit=1000)

        invoice_by_partner = {}
        for invoice in invoices:
            invoice_by_partner.setdefault(invoice.partner_id.id, []).append({
                "id": invoice.id,
                "name": invoice.name,
                "move_type": invoice.move_type,
                "state": invoice.state,
                "payment_state": invoice.payment_state,
                "invoice_date": invoice.invoice_date,
                "due_date": invoice.invoice_date_due,
                "total": _number(invoice.amount_total),
                "residual": _number(invoice.amount_residual),
                "currency": invoice.currency_id.name,
                "is_overdue": bool(
                    invoice.invoice_date_due
                    and invoice.invoice_date_due < today
                    and invoice.amount_residual > 0),
            })
        order_by_partner = {}
        for order in orders:
            order_by_partner.setdefault(order.partner_id.id, []).append({
                "id": order.id,
                "name": order.name,
                "date": order.date_order,
                "state": order.state,
                "total": _number(order.amount_total),
                "currency": order.currency_id.name,
                "invoice_status": order.invoice_status,
            })
        picking_by_partner = {}
        for picking in pickings:
            picking_by_partner.setdefault(picking.partner_id.id, []).append({
                "id": picking.id,
                "name": picking.name,
                "scheduled_date": picking.scheduled_date,
                "state": picking.state,
                "origin": picking.origin or "",
            })

        customers_payload = []
        for partner in partners:
            allowed_lists = partner.vuma_allowed_price_list_ids
            default_list = allowed_lists.filtered(
                lambda item: (item.code or "").lower() == "account")[:1] or \
                allowed_lists[:1]
            customers_payload.append({
                "id": partner.id,
                "name": partner.name,
                "display_name": partner.display_name,
                "company_name": partner.commercial_company_name or "",
                "parent_id": partner.parent_id.id or None,
                "is_company": partner.is_company,
                "type": partner.type or "",
                "phone": partner.phone or "",
                # This Odoo build has no separate `mobile` field on
                # res.partner; keep the key so older app builds still parse.
                "mobile": getattr(partner, "mobile", False) or "",
                "email": partner.email or "",
                "vat": partner.vat or "",
                "street": partner.street or "",
                "street2": partner.street2 or "",
                "city": partner.city or "",
                "zip": partner.zip or "",
                "state": partner.state_id.name or "",
                "country": partner.country_id.name or "",
                "credit_limit": _number(partner.credit_limit),
                "balance": _number(partner.vuma_outstanding_balance),
                "overdue": _number(partner.vuma_overdue_amount),
                "overdue_count": partner.vuma_overdue_invoice_count or 0,
                "oldest_due": partner.vuma_oldest_due_date or "",
                "on_hold": bool(partner.vuma_credit_hold),
                "rating": partner.vuma_account_rating or "",
                "payment_term": partner.property_payment_term_id.name or "",
                "pricelist": partner.property_product_pricelist.name or "",
                "price_list_id": default_list.id or None,
                "price_list_name": default_list.name or "",
                "allowed_price_lists": [{
                    "id": item.id,
                    "name": item.name,
                    "code": item.code or "",
                } for item in allowed_lists],
                "discount_percent": _number(partner.vuma_discount_percent),
                "max_discount_percent": _number(
                    partner.vuma_max_discount_percent),
                "salesperson": partner.user_id.name or "",
                "salesperson_id": partner.user_id.id or None,
                "comment": partner.comment or "",
                "delivery_contact": partner.vuma_delivery_contact_name or "",
                "delivery_phone": partner.vuma_delivery_contact_phone or "",
                "delivery_window": partner.vuma_delivery_window or "",
                "delivery_instructions":
                    partner.vuma_delivery_instructions or "",
                "delivery_street": partner.vuma_delivery_street or "",
                "delivery_city": partner.vuma_delivery_city or "",
                "delivery_zip": partner.vuma_delivery_zip or "",
                "groups": [group.name for group in
                           partner.vuma_customer_group_ids],
                "invoices": invoice_by_partner.get(partner.id, []),
                "orders": order_by_partner.get(partner.id, []),
                "deliveries": picking_by_partner.get(partner.id, []),
                "active": partner.active,
                "updated_at": partner.write_date,
            })
        return _json({
            "ok": True,
            "customers": customers_payload,
            "paging": paging,
        })

    # ---------------------------------------------------------------- orders
    @http.route("/vuma/mobile/orders", type="http", auth="public",
                methods=["GET", "POST"], csrf=False)
    def orders(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        if request.httprequest.method == "GET":
            return self._list_orders()
        return self._create_order()

    def _list_orders(self):
        MobileOrder = request.env["vuma.mobile.order"]
        domain = [("user_id", "=", request.env.user.id)]
        if self._permissions()["is_manager"]:
            domain = []
        records = MobileOrder.search(domain, order="create_date desc, id desc",
                                     limit=100)
        return _json({
            "ok": True,
            "orders": [{
                "client_uuid": record.client_uuid,
                "state": record.state,
                "customer": record.partner_id.display_name,
                "company": record.company_id.name,
                "order_id": record.sale_order_id.id or None,
                "order_name": record.sale_order_id.name or "",
                "order_state": record.sale_order_id.state or "",
                "total": _number(record.sale_order_id.amount_total),
                "currency": record.sale_order_id.currency_id.name or "",
                "error": record.error or "",
                "created_at": record.create_date,
                "processed_at": record.processed_date,
            } for record in records],
        })

    def _create_order(self):
        permissions = self._permissions()
        if not permissions["can_order"]:
            return _json({
                "ok": False,
                "error": _("This account may not create quotations."),
            }, 403)
        payload = self._payload()
        client_uuid = (payload.get("client_uuid") or "").strip()
        if not client_uuid:
            return _json({
                "ok": False,
                "error": _("A client UUID is required."),
            }, 400)
        MobileOrder = request.env["vuma.mobile.order"].sudo()
        existing = MobileOrder.search(
            [("client_uuid", "=", client_uuid)], limit=1)
        if existing:
            if existing.state == "processed":
                return _json({
                    "ok": True,
                    "duplicate": True,
                    "order": existing._result_dict(),
                })
            if existing.user_id != request.env.user:
                return _json({
                    "ok": False,
                    "error": _("This queued order belongs to another user."),
                }, 409)
            existing = existing.with_env(request.env)
            existing.write({"state": "received", "error": False})
        else:
            partner = request.env["res.partner"].sudo().browse(
                _int(payload.get("partner_id"))).exists()
            company = request.env["res.company"].browse(
                _int(payload.get("company_id"))).exists()
            if not partner or partner.customer_rank <= 0:
                return _json({
                    "ok": False,
                    "error": _("Choose a customer."),
                }, 400)
            if not company or company not in request.env.companies:
                return _json({
                    "ok": False,
                    "error": _("Choose one of your companies."),
                }, 400)
            existing = MobileOrder.create({
                "client_uuid": client_uuid,
                "user_id": request.env.user.id,
                "partner_id": partner.id,
                "company_id": company.id,
                "payload": json.dumps(payload, default=str),
                "state": "received",
            })
        record = existing.with_env(request.env)
        try:
            result = record._create_quotation(payload)
        except (UserError, ValidationError, AccessError, ValueError) as exc:
            message = exc.args[0] if exc.args else str(exc)
            record.write({
                "state": "failed",
                "error": str(message),
                "processed_date": fields.Datetime.now(),
            })
            return _json({
                "ok": False,
                "state": "failed",
                "error": str(message),
                "client_uuid": client_uuid,
            }, 400)
        except Exception as exc:  # noqa: BLE001 - preserve the queued request
            _logger.exception("Vuma mobile order failed: %s", exc)
            record.write({
                "state": "failed",
                "error": _("The quotation could not be created."),
                "processed_date": fields.Datetime.now(),
            })
            return _json({
                "ok": False,
                "state": "failed",
                "error": _("The quotation could not be created."),
                "client_uuid": client_uuid,
            }, 500)
        record.write({
            "state": "processed",
            "sale_order_id": result.get("order_id") or False,
            "result": json.dumps(result, default=str),
            "error": False,
            "processed_date": fields.Datetime.now(),
        })
        return _json({
            "ok": True,
            "duplicate": False,
            "order": result,
        })

    # -------------------------------------------------------------- actions
    #: Field actions the mobile app is allowed to raise.  Everything else
    #: stays behind the browser field app, which has its own screens.
    ALLOWED_ACTIONS = ("collection", "credit")

    @http.route("/vuma/mobile/actions", type="http", auth="public",
                methods=["GET", "POST"], csrf=False)
    def actions(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        if request.httprequest.method == "GET":
            return self._list_actions()
        return self._run_actions()

    def _list_actions(self):
        """Recent field actions raised by this user, for support and retry."""
        records = request.env["vuma.field.action"].sudo().search([
            ("user_id", "=", request.env.user.id),
        ], order="create_date desc, id desc", limit=100)
        return _json({
            "ok": True,
            "actions": [{
                "client_uuid": record.client_uuid,
                "type": record.action_type,
                "state": record.state,
                "error": record.error or "",
                "result": self._as_dict(record.result),
                "created_at": record.create_date,
                "processed_at": record.processed_date,
            } for record in records],
        })

    def _run_actions(self):
        """Queue and immediately replay one action or a small batch."""
        payload = self._payload()
        items = payload.get("actions")
        if items is None:
            items = [payload]
        if not isinstance(items, list):
            return _json({"ok": False, "error": "Invalid request."}, 400)
        if not items:
            return _json({"ok": False, "error": "No action supplied."}, 400)
        if len(items) > 50:
            return _json(
                {"ok": False, "error": "Too many actions in one request."}, 400)
        return _json({
            "ok": True,
            "results": [self._run_one_action(item or {}) for item in items],
        })

    def _run_one_action(self, item):
        action_type = str(item.get("type") or "").strip()
        client_uuid = str(item.get("client_uuid") or "").strip()
        body = item.get("payload")
        result = {
            "ok": False,
            "type": action_type,
            "client_uuid": client_uuid,
            "state": "",
            "error": "",
            "result": {},
        }
        if not client_uuid:
            result["error"] = "A client UUID is required."
            return result
        if action_type not in self.ALLOWED_ACTIONS:
            result["error"] = "Unsupported action type."
            return result
        if not isinstance(body, dict):
            result["error"] = "Invalid payload."
            return result

        Action = request.env["vuma.field.action"].sudo()
        try:
            action = Action.receive(action_type, client_uuid, body)
        except Exception as exc:  # noqa: BLE001 - reported to the tablet
            _logger.exception("Vuma mobile action could not be queued")
            result["error"] = str(exc) or "The action could not be queued."
            return result

        # ``receive`` marks anything it has seen before as ``duplicate``.  A
        # previous *failed* attempt has no result yet, so reset it and let the
        # queue try again; a completed one keeps its original result.
        if action.state == "duplicate" and not action.result:
            action.write({"state": "received", "error": False})
        if action.state == "received":
            action.process()
            action.invalidate_recordset()

        result.update({
            "ok": action.state in ("processed", "duplicate"),
            "type": action.action_type,
            "state": action.state,
            "error": action.error or "",
            "result": self._as_dict(action.result),
        })
        return result

    @staticmethod
    def _as_dict(raw):
        try:
            data = json.loads(raw or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}
