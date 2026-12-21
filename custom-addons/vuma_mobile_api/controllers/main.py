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
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from odoo import Command, _, api, fields, http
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
        # Intercompany prices are reserved for our own group stores and are
        # deliberately hidden from the tablet app.
        return [{
            "id": price_list.id,
            "name": price_list.name,
            "code": price_list.code or "",
            "intercompany": price_list.intercompany,
        } for price_list in lists.filtered(lambda item: not item.intercompany)]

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

    def _app_role(self):
        """Which Vuma app is calling (reps, office, dispatch, ...)."""
        return (
            request.httprequest.headers.get("X-Vuma-App") or ""
        ).strip().lower()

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
                        "Sign in through the Vuma web app first."),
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

        # Cost and markup stay private.  Sales reps get pack sizes and
        # pricing only, and the field-rep app never receives cost/markup even
        # if the signed-in account also carries manager groups.
        can_see_cost = (
            self._permissions()["is_manager"]
            and self._app_role() != "reps"
        )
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
            template_packs = []
            for pack in template.vuma_pack_line_ids:
                pack_payload = {
                    "id": pack.id,
                    "name": pack.name,
                    "pack_qty": _number(pack.pack_qty),
                    "pack_uom": pack.pack_uom_id.name,
                    "units_per_pack": _number(pack.units_per_pack),
                    "price": _number(pack.price),
                    "selling_ex_vat": _number(pack.vuma_selling_ex_vat),
                    "selling_inc_vat": _number(pack.vuma_selling_inc_vat),
                    "vat_percent": _number(pack.vat_percent),
                    "current_selling_price": _number(
                        pack.current_selling_price),
                    "activate": pack.activate or "",
                    "barcode": pack.barcode or "",
                    "sequence": pack.sequence,
                    "product_ids": pack.product_ids.ids,
                }
                # Cost and markup are confidential: only managers/owners get
                # them from the API. Sales reps receive pack sizes and prices.
                if can_see_cost:
                    pack_payload.update({
                        "landed_cost": _number(pack.landed_cost),
                        "gross_profit_percent": _number(
                            pack.gross_profit_percent),
                        "markup_percent": _number(pack.vuma_markup_percent),
                        "markup_value": _number(pack.vuma_markup_value),
                    })
                template_packs.append(pack_payload)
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
            } for price in template.vuma_price_line_ids
                if not price.price_list_id.intercompany]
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
            product_payload = {
                "id": template.id,
                "name": template.name,
                "code": template.default_code or "",
                # Which trading company owns this line. The tablet needs it to
                # tell a rep, before they tap Add, that a Siyaya DC product
                # cannot go into a Trade Rite only basket -- and to label the
                # catalogue when both companies are in scope.
                "company_id": template.company_id.id or None,
                "company_name": template.company_id.name or "",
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
            }
            if can_see_cost:
                landed = _number(template._vuma_nett_cost_value())
                selling_ex = _number(template.vuma_selling_ex_vat)
                product_payload.update({
                    "landed_cost": landed,
                    "gross_profit_percent": (
                        (selling_ex - landed) / selling_ex * 100.0
                        if selling_ex else 0.0),
                    "markup_percent": _number(template.vuma_markup_percent),
                    "markup_value": _number(template.vuma_markup_value),
                })
            products_payload.append(product_payload)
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
            # The feed is fetched with sudo(), so without this a rep would be
            # handed invoices of companies their user is not even allowed in.
            ("company_id", "in", company_ids),
            "|", ("invoice_date", ">=", cutoff),
            ("amount_residual", "!=", 0),
        ], order="invoice_date desc, id desc", limit=5000)
        orders = request.env["sale.order"].sudo().search([
            ("partner_id", "in", partner_ids),
            ("company_id", "in", company_ids),
        ], order="date_order desc, id desc", limit=2500)
        pickings = request.env["stock.picking"].sudo().search([
            ("partner_id", "in", partner_ids),
            ("company_id", "in", company_ids),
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
                # Which trading company is owed this money. The tablet filters
                # its own scope against this and settles Trade Rite and Siyaya
                # DC invoices with one receipt.
                "company_id": invoice.company_id.id or None,
                "company_name": invoice.company_id.name or "",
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
                "delivery_started": picking.vuma_delivery_started,
                "duration_minutes": _number(
                    picking.vuma_delivery_duration_minutes),
                "duration_hours": _number(picking.vuma_delivery_duration_hours),
                "pod_state": picking.vuma_pod_state or "",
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

    # ------------------------------------------------------- customers (edit)
    def _customer_update_vals(self, partner, payload):
        env = request.env
        values = {}
        text_map = {
            "name": "name",
            "email": "email",
            "vat": "vat",
            "street": "street",
            "street2": "street2",
            "city": "city",
            "zip": "zip",
            "comment": "comment",
            "ref": "ref",
            "website": "website",
            "delivery_contact": "vuma_delivery_contact_name",
            "delivery_phone": "vuma_delivery_contact_phone",
            "delivery_window": "vuma_delivery_window",
            "delivery_instructions": "vuma_delivery_instructions",
            "delivery_street": "vuma_delivery_street",
            "delivery_street2": "vuma_delivery_street2",
            "delivery_city": "vuma_delivery_city",
            "delivery_zip": "vuma_delivery_zip",
            "delivery_building_name": "vuma_delivery_building_name",
            "delivery_unit_number": "vuma_delivery_unit_number",
        }
        for key, field_name in text_map.items():
            if key in payload and payload.get(key) is not None:
                value = str(payload.get(key) or "").strip() \
                    if key != "comment" and key != "delivery_instructions" \
                    else str(payload.get(key) or "")
                values[field_name] = value or False
        phone = payload.get("phone")
        if phone is None and payload.get("mobile") is not None:
            phone = payload.get("mobile")
        if phone is not None:
            values["phone"] = str(phone or "").strip() or False
        if "name" in values and not values["name"]:
            raise ValueError("The customer name cannot be empty.")
        if "email" in values and values["email"] and "@" not in values["email"]:
            raise ValueError("Enter a valid email address.")
        if "credit_limit" in payload and payload.get("credit_limit") not in (None, ""):
            try:
                limit = float(payload.get("credit_limit"))
            except (TypeError, ValueError):
                raise ValueError("Credit limit must be a number.")
            if limit < 0:
                raise ValueError("Credit limit cannot be negative.")
            values["credit_limit"] = limit
        # State / country names or database ids for the billing address.
        country = partner.country_id
        if payload.get("country_id"):
            country = env["res.country"].sudo().browse(
                _int(payload.get("country_id"))).exists()
            if not country:
                raise ValueError("The country does not exist.")
        elif payload.get("country"):
            found = env["res.country"].sudo().search([
                "|", ("name", "ilike", str(payload.get("country"))),
                ("code", "=", str(payload.get("country")).upper()),
            ], limit=1)
            if found:
                country = found
        if country and country != partner.country_id:
            values["country_id"] = country.id
        if payload.get("state_id"):
            state = env["res.country.state"].sudo().browse(
                _int(payload.get("state_id"))).exists()
            if not state:
                raise ValueError("The state/province does not exist.")
            values["state_id"] = state.id
        elif payload.get("state"):
            domain = [("name", "ilike", str(payload.get("state")))]
            if country:
                domain.append(("country_id", "=", country.id))
            state = env["res.country.state"].sudo().search(domain, limit=1)
            if state:
                values["state_id"] = state.id
        delivery_country = partner.vuma_delivery_country_id
        if payload.get("delivery_country_id"):
            delivery_country = env["res.country"].sudo().browse(
                _int(payload.get("delivery_country_id"))).exists()
            if delivery_country:
                values["vuma_delivery_country_id"] = delivery_country.id
        elif payload.get("delivery_country"):
            found = env["res.country"].sudo().search([
                "|", ("name", "ilike", str(payload.get("delivery_country"))),
                ("code", "=", str(payload.get("delivery_country")).upper()),
            ], limit=1)
            if found:
                values["vuma_delivery_country_id"] = found.id
                delivery_country = found
        if payload.get("delivery_state_id"):
            state = env["res.country.state"].sudo().browse(
                _int(payload.get("delivery_state_id"))).exists()
            if state:
                values["vuma_delivery_state_id"] = state.id
        elif payload.get("delivery_state"):
            domain = [("name", "ilike", str(payload.get("delivery_state")))]
            if delivery_country:
                domain.append(("country_id", "=", delivery_country.id))
            state = env["res.country.state"].sudo().search(domain, limit=1)
            if state:
                values["vuma_delivery_state_id"] = state.id
        if payload.get("payment_term_id"):
            term = env["account.payment.term"].sudo().browse(
                _int(payload.get("payment_term_id"))).exists()
            if term:
                values["property_payment_term_id"] = term.id
        elif payload.get("payment_term"):
            term = env["account.payment.term"].sudo().search([
                ("name", "ilike", str(payload.get("payment_term"))),
            ], limit=1)
            if term:
                values["property_payment_term_id"] = term.id
        return values

    def _customer_edit_payload(self, partner):
        return {
            "id": partner.id,
            "name": partner.name or "",
            "display_name": partner.display_name or "",
            "company_name": partner.commercial_company_name or "",
            "phone": partner.phone or "",
            "mobile": getattr(partner, "mobile", False) or partner.phone or "",
            "email": partner.email or "",
            "vat": partner.vat or "",
            "street": partner.street or "",
            "street2": partner.street2 or "",
            "city": partner.city or "",
            "zip": partner.zip or "",
            "state": partner.state_id.name or "",
            "country": partner.country_id.name or "",
            "comment": partner.comment or "",
            "credit_limit": _number(partner.credit_limit),
            "payment_term": partner.property_payment_term_id.name or "",
            "delivery_contact": partner.vuma_delivery_contact_name or "",
            "delivery_phone": partner.vuma_delivery_contact_phone or "",
            "delivery_window": partner.vuma_delivery_window or "",
            "delivery_instructions": partner.vuma_delivery_instructions or "",
            "delivery_street": partner.vuma_delivery_street or "",
            "delivery_street2": partner.vuma_delivery_street2 or "",
            "delivery_city": partner.vuma_delivery_city or "",
            "delivery_zip": partner.vuma_delivery_zip or "",
            "active": partner.active,
            "updated_at": partner.write_date,
        }

    def _update_customer(self, partner_id, payload):
        permissions = self._permissions()
        user = request.env.user
        if not (permissions["is_manager"] or permissions["can_order"]
                or user.has_group("vuma_retail_ops.group_vuma_sales_rep")):
            return _json({
                "ok": False,
                "error": "This account may not update customers.",
            }, 403)
        if not partner_id and isinstance(payload, dict):
            partner_id = payload.get("customer_id") or payload.get("partner_id") \
                or payload.get("id")
        partner = request.env["res.partner"].sudo().browse(
            _int(partner_id)).exists()
        if not partner or partner.customer_rank <= 0:
            return _json({
                "ok": False,
                "error": "Customer not found.",
            }, 404)
        if partner.company_id and partner.company_id.id not in self._company_ids() \
                and not permissions["is_manager"]:
            return _json({
                "ok": False,
                "error": "This customer belongs to another company.",
            }, 403)
        try:
            values = self._customer_update_vals(partner, payload or {})
        except ValueError as exc:
            return _json({"ok": False, "error": str(exc)}, 400)
        if not values:
            return _json({
                "ok": False,
                "error": "No customer fields were supplied.",
            }, 400)
        try:
            # Keep the explicit company scope when writing from sudo, so
            # multi-company record rules still see the right companies.
            partner.with_company(partner.company_id or request.env.company) \
                .write(values)
        except (UserError, ValidationError, AccessError) as exc:
            return _json({
                "ok": False,
                "error": exc.args[0] if exc.args else str(exc),
            }, 400)
        partner.invalidate_recordset()
        return _json({
            "ok": True,
            "customer": self._customer_edit_payload(partner),
        })

    @http.route("/vuma/mobile/customers/update", type="http", auth="public",
                methods=["POST", "PUT"], csrf=False)
    def customer_update(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        return self._update_customer(None, self._payload())

    @http.route("/vuma/mobile/customers/<int:partner_id>", type="http",
                auth="public", methods=["POST", "PUT"], csrf=False)
    def customer_update_by_id(self, partner_id=None, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        return self._update_customer(partner_id, self._payload())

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
            company = request.env["res.company"].browse(
                _int(payload.get("company_id"))).exists()
            if not company or company not in request.env.companies:
                return _json({
                    "ok": False,
                    "error": _("Choose one of your companies."),
                }, 400)
            lead = payload.get("lead")
            if isinstance(lead, dict) and (
                    (lead.get("name") or "").strip()
                    or (lead.get("company_name") or "").strip()):
                try:
                    partner = MobileOrder._vuma_resolve_lead_partner(
                        payload, company)
                except (UserError, ValidationError, ValueError, AccessError) as exc:
                    return _json({
                        "ok": False,
                        "error": exc.args[0] if exc.args else str(exc),
                    }, 400)
            else:
                partner = request.env["res.partner"].sudo().browse(
                    _int(payload.get("partner_id"))).exists()
            if not partner or partner.customer_rank <= 0:
                return _json({
                    "ok": False,
                    "error": _("Choose a customer."),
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

    # ------------------------------------------------- signature & locations
    def _can_act_on_picking(self, picking):
        user = request.env.user
        permissions = self._permissions()
        return bool(
            permissions["is_manager"] or permissions["can_order"]
            or user.has_group("vuma_retail_ops.group_vuma_driver")
            or user.has_group("vuma_retail_ops.group_vuma_sales_rep")
            or picking.user_id == user
            or (picking.vuma_trip_id
                and picking.vuma_trip_id.driver_id == user))

    @http.route([
        "/vuma/mobile/signature",
        "/vuma/mobile/pod/signature",
        "/vuma/mobile/deliveries/<int:picking_id>/signature",
    ], type="http", auth="public", methods=["POST"], csrf=False)
    def signature(self, picking_id=None, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        payload = self._payload()
        picking_id = picking_id or payload.get("picking_id") \
            or payload.get("delivery_id") or payload.get("id")
        invoice = request.env["account.move"].sudo().browse(
            _int(payload.get("invoice_id"))).exists()
        picking = request.env["stock.picking"].sudo().browse(
            _int(picking_id)).exists()
        if not picking and invoice and invoice.move_type == "out_invoice":
            # Signing on the tablet from an invoice modal: use the delivery
            # that shipped the invoice, or record the signature on the invoice.
            related_pickings = invoice.invoice_line_ids.sale_line_ids.order_id \
                .picking_ids.filtered(
                    lambda p: p.picking_type_code == "outgoing"
                    and p.state not in ("cancel",))
            picking = related_pickings[:1]
            if not picking:
                partner = invoice.partner_id
                if partner.company_id and partner.company_id.id not in \
                        self._company_ids():
                    return _json({
                        "ok": False,
                        "error": _("You may not sign this invoice."),
                    }, 403)
                signature = payload.get("signature") or \
                    payload.get("signature_base64") or ""
                if isinstance(signature, str) and signature.startswith("data:"):
                    signature = signature.split(",", 1)[-1]
                name = (payload.get("name") or payload.get("received_by")
                        or partner.name or "").strip()
                if not signature.strip() or not name:
                    return _json({
                        "ok": False,
                        "error": _("The signature and signer name are required."),
                    }, 400)
                try:
                    if "signature" in invoice._fields:
                        invoice.write({
                            "signature": signature,
                            "signed_by": name,
                            "signed_on": fields.Datetime.now(),
                            "signature_requested": False,
                        })
                    else:
                        invoice.message_post(body=_(
                            "Customer signature captured by %s.", name))
                except (UserError, ValidationError, AccessError) as exc:
                    return _json({
                        "ok": False,
                        "error": exc.args[0] if exc.args else str(exc),
                    }, 400)
                email_to = (payload.get("email") or payload.get("email_to")
                            or partner.email or "").strip()
                emailed = False
                email_error = ""
                if payload.get("send_email") is not False and email_to:
                    try:
                        template = request.env.ref(
                            "account.email_template_edi_invoice",
                            raise_if_not_found=False)
                        if template:
                            mail_id = template.send_mail(
                                invoice.id, force_send=False)
                            mail = request.env["mail.mail"].sudo().browse(mail_id)
                            mail.write({
                                "email_to": email_to,
                                "email_from": invoice.company_id.email
                                or request.env.user.email or False,
                            })
                            emailed = True
                    except Exception as exc:  # noqa: BLE001
                        _logger.exception("Could not email signed invoice")
                        email_error = str(exc)
                return _json({
                    "ok": True,
                    "invoice_id": invoice.id,
                    "delivery": invoice.name,
                    "signature_saved": True,
                    "signed_by": name,
                    "signed_on": fields.Datetime.now(),
                    "emailed": emailed,
                    "email_to": email_to,
                    "email_error": email_error,
                })
        if not picking:
            return _json({
                "ok": False,
                "error": _("The delivery was not found."),
            }, 404)
        if not self._can_act_on_picking(picking):
            return _json({
                "ok": False,
                "error": _("You may not capture a signature for this delivery."),
            }, 403)
        signature = payload.get("signature") or payload.get("signature_base64") or ""
        if isinstance(signature, str) and signature.startswith("data:"):
            signature = signature.split(",", 1)[-1]
        if not (signature or "").strip():
            return _json({
                "ok": False,
                "error": _("The customer signature is required."),
            }, 400)
        photo = payload.get("photo") or ""
        if isinstance(photo, str) and photo.startswith("data:"):
            photo = photo.split(",", 1)[-1]
        name = (payload.get("name") or payload.get("received_by")
                or picking.vuma_pod_name or picking.partner_id.name or "").strip()
        if not name:
            return _json({
                "ok": False,
                "error": _("The name of the person receiving the goods is required."),
            }, 400)
        try:
            picking.sudo().action_vuma_capture_pod({
                "name": name,
                "signature": signature,
                "photo": photo or False,
                "id_number": payload.get("id_number") or "",
                "damage": bool(payload.get("damage")),
                "latitude": payload.get("latitude") or 0.0,
                "longitude": payload.get("longitude") or 0.0,
                "notes": payload.get("notes") or "",
                "result": payload.get("result") or "full",
            })
        except (UserError, ValidationError, AccessError) as exc:
            return _json({
                "ok": False,
                "error": exc.args[0] if exc.args else str(exc),
            }, 400)
        emailed = False
        email_error = ""
        email_to = (payload.get("email") or payload.get("email_to")
                    or picking.partner_id.email or "").strip()
        send_email = payload.get("send_email")
        if send_email is None:
            send_email = True
        if send_email and email_to:
            try:
                template = request.env.ref(
                    "vuma_retail_ops.mail_template_pod",
                    raise_if_not_found=False)
                if template:
                    if picking.partner_id.email == email_to:
                        picking.sudo().action_vuma_email_pod()
                        mailed = request.env["mail.mail"].sudo().search([
                            ("model", "=", "stock.picking"),
                            ("res_id", "=", picking.id),
                        ], order="id desc", limit=1)
                        emailed = bool(mailed)
                    else:
                        mail_id = template.send_mail(
                            picking.id, force_send=False)
                        mail = request.env["mail.mail"].sudo().browse(mail_id)
                        mail.write({
                            "email_to": email_to,
                            "email_from": picking.company_id.email
                            or request.env.user.email or False,
                        })
                        emailed = True
            except Exception as exc:  # noqa: BLE001 - signature still saved
                _logger.exception("Could not email POD signature")
                email_error = str(exc)
        if send_email and not email_to:
            email_error = _("The customer has no email address.")
        return _json({
            "ok": True,
            "picking_id": picking.id,
            "delivery": picking.name,
            "pod_state": picking.vuma_pod_state,
            "signed_by": picking.vuma_pod_name,
            "signed_on": picking.vuma_pod_signed_on,
            "signature_saved": bool(picking.vuma_pod_signature),
            "emailed": emailed,
            "email_to": email_to,
            "email_error": email_error,
        })

    @http.route("/vuma/mobile/deliveries/<int:picking_id>/start", type="http",
                auth="public", methods=["POST"], csrf=False)
    def delivery_start(self, picking_id=None, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        picking = request.env["stock.picking"].sudo().browse(
            _int(picking_id)).exists()
        if not picking:
            return _json({
                "ok": False,
                "error": _("The delivery was not found."),
            }, 404)
        if not self._can_act_on_picking(picking) \
                and picking.vuma_trip_id \
                and picking.vuma_trip_id.driver_id != request.env.user:
            return _json({
                "ok": False,
                "error": _("You may not start this delivery."),
            }, 403)
        try:
            picking.sudo().action_vuma_start_delivery()
        except (UserError, AccessError) as exc:
            return _json({
                "ok": False,
                "error": exc.args[0] if exc.args else str(exc),
            }, 400)
        return _json({
            "ok": True,
            "picking_id": picking.id,
            "delivery": picking.name,
            "delivery_started": picking.vuma_delivery_started,
            "duration_minutes": picking.vuma_delivery_duration_minutes,
            "duration_hours": picking.vuma_delivery_duration_hours,
        })

    @http.route("/vuma/mobile/routes", type="http", auth="public",
                methods=["GET"], csrf=False)
    def routes(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        user = request.env.user
        company_ids = self._company_ids()
        plans = request.env["vuma.route.plan"].sudo().search([
            ("user_id", "=", user.id),
            ("company_id", "in", company_ids),
            ("state", "not in", ("completed", "cancelled")),
        ], order="date asc, id asc", limit=20)
        trips = request.env["vuma.delivery.trip"].sudo().search([
            ("driver_id", "=", user.id),
            ("company_id", "in", company_ids),
            ("state", "not in", ("closed", "cancelled")),
        ], order="date asc, id asc", limit=20)
        routes = [plan._vuma_route_payload() for plan in plans]
        routes += [trip._vuma_route_payload() for trip in trips]

        def _rank(route):
            state = route.get("state") or ""
            state_rank = {
                "in_progress": 0, "planned": 1, "draft": 2, "completed": 3,
            }.get(state, 4)
            return (state_rank, str(route.get("date") or ""),
                    int(route.get("id") or 0))
        routes.sort(key=_rank)
        return _json({"ok": True, "routes": routes})

    @http.route("/vuma/mobile/routes/<string:kind>/<int:route_id>/action",
                type="http", auth="public", methods=["POST"], csrf=False)
    def route_action(self, kind=None, route_id=None, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        payload = self._payload()
        action = str(payload.get("action") or "").strip().lower()
        stop_id = _int(payload.get("stop_id")) if payload.get("stop_id") else None
        notes = payload.get("notes") or None
        user = request.env.user
        manager = self._permissions()["is_manager"]
        if kind == "plan":
            plan = request.env["vuma.route.plan"].sudo().browse(
                _int(route_id)).exists()
            if not plan:
                return _json({"ok": False, "error": _("Route plan not found.")}, 404)
            if plan.user_id != user and not manager:
                return _json({
                    "ok": False,
                    "error": _("This route is assigned to another user."),
                }, 403)
            try:
                if stop_id:
                    plan.action_vuma_stop(
                        stop_id, action, user=user, notes=notes)
                elif action in ("start", "plan", "complete", "cancel"):
                    if action == "start":
                        plan.action_start()
                    elif action == "plan":
                        plan.action_plan()
                    elif action == "complete":
                        plan.action_complete()
                    else:
                        plan.action_cancel()
                else:
                    raise UserError(_("Unsupported route action."))
            except (UserError, ValidationError, AccessError) as exc:
                request.env.cr.rollback()
                return _json({
                    "ok": False,
                    "error": exc.args[0] if exc.args else str(exc),
                }, 400)
            return _json({"ok": True, "route": plan._vuma_route_payload()})
        if kind == "trip":
            trip = request.env["vuma.delivery.trip"].sudo().browse(
                _int(route_id)).exists()
            if not trip:
                return _json({"ok": False, "error": _("Route trip not found.")}, 404)
            if trip.driver_id != user and not manager:
                return _json({
                    "ok": False,
                    "error": _("This trip is assigned to another driver."),
                }, 403)
            try:
                if stop_id:
                    trip.action_vuma_stop(
                        stop_id, action, user=user, notes=notes)
                else:
                    trip.action_vuma_route_action(action)
            except (UserError, ValidationError, AccessError) as exc:
                request.env.cr.rollback()
                return _json({
                    "ok": False,
                    "error": exc.args[0] if exc.args else str(exc),
                }, 400)
            return _json({"ok": True, "route": trip._vuma_route_payload()})
        return _json({"ok": False, "error": _("Unknown route type.")}, 400)

    # ------------------------------------------------------- office tools
    def _require_office_manager(self):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        if not self._permissions()["is_manager"]:
            return _json({
                "ok": False,
                "error": _(
                    "Only a manager can use route planning and the vehicle "
                    "tracker."),
            }, 403)
        return None

    def _office_company_ids(self):
        company_ids = request.env.user.company_ids.ids
        return company_ids or self._company_ids()

    @staticmethod
    def _office_address(partner, delivery=True):
        if not partner:
            return ""
        if delivery:
            parts = [
                partner.vuma_delivery_street or partner.street or "",
                partner.vuma_delivery_street2 or partner.street2 or "",
                partner.vuma_delivery_city or partner.city or "",
                partner.vuma_delivery_zip or partner.zip or "",
            ]
        else:
            parts = [
                partner.street or "", partner.street2 or "",
                partner.city or "", partner.zip or "",
            ]
        return ", ".join(part.strip() for part in parts if part and part.strip())

    @staticmethod
    def _office_parse_datetime(value):
        if not value:
            return False
        text = str(value).strip()
        if not text:
            return False
        try:
            parsed = fields.Datetime.to_datetime(text.replace("T", " "))
            if parsed and parsed.tzinfo:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed
        except Exception:
            return False

    @http.route("/vuma/mobile/office/route-plans", type="http", auth="public",
                methods=["GET"], csrf=False)
    def office_route_plans(self, **kwargs):
        error = self._require_office_manager()
        if error:
            return error
        request.env["vuma.route.plan"].sudo().flush_model()
        plans = request.env["vuma.route.plan"].sudo().search([
            ("company_id", "in", self._office_company_ids()),
        ], order="date desc, id desc", limit=200)
        users = request.env["res.users"].sudo().search([
            ("share", "=", False),
            ("active", "=", True),
            ("company_ids", "in", self._office_company_ids()),
        ], order="name")
        staff = []
        for user in users:
            if user.has_group("vuma_retail_ops.group_vuma_driver"):
                role = "driver"
            elif user.has_group("vuma_retail_ops.group_vuma_sales_rep"):
                role = "rep"
            else:
                role = "rep"
            staff.append({
                "id": user.id,
                "name": user.name or user.login or "",
                "login": user.login or "",
                "role": role,
            })
        return _json({
            "ok": True,
            "plans": [plan._vuma_route_payload() for plan in plans],
            "staff": staff,
        })

    @http.route("/vuma/mobile/office/route-plans", type="http", auth="public",
                methods=["POST"], csrf=False)
    def office_route_plan_save(self, **kwargs):
        error = self._require_office_manager()
        if error:
            return error
        payload = self._payload()
        Plan = request.env["vuma.route.plan"].sudo()
        plan_id = _int(payload.get("id") or payload.get("plan_id"))
        plan = Plan.browse(plan_id).exists() if plan_id else Plan
        company_ids = self._office_company_ids()
        date_value = fields.Date.context_today(request.env.user)
        if payload.get("date"):
            try:
                date_value = fields.Date.to_date(payload.get("date"))
            except Exception:
                return _json({
                    "ok": False,
                    "error": _("Enter a valid route date (YYYY-MM-DD)."),
                }, 400)
        user = request.env["res.users"].sudo().browse(
            _int(payload.get("user_id"))).exists()
        if not user or user.share or not user.active:
            return _json({
                "ok": False,
                "error": _("Choose the driver or representative for this route."),
            }, 400)
        if plan and plan.company_id.id not in company_ids:
            return _json({
                "ok": False,
                "error": _("This route belongs to another company."),
            }, 403)
        company = plan.company_id if plan else (
            user.company_id if user.company_id.id in company_ids
            else request.env["res.company"].browse(company_ids[0]))
        role = str(payload.get("role") or "").strip().lower()
        if role not in ("rep", "driver"):
            role = (
                "driver"
                if user.has_group("vuma_retail_ops.group_vuma_driver")
                and not user.has_group("vuma_retail_ops.group_vuma_sales_rep")
                else "rep"
            )
        vals = {
            "date": date_value,
            "user_id": user.id,
            "role": role,
            "vehicle": (payload.get("vehicle") or "").strip() or False,
            "town": (payload.get("town") or "").strip() or False,
            "notes": payload.get("notes") or False,
        }
        if not plan:
            vals["company_id"] = company.id
        commands = []
        stops_payload = payload.get("stops")
        if not isinstance(stops_payload, list):
            stops_payload = None
        if stops_payload is not None:
            existing = {stop.id: stop for stop in plan.stop_ids} if plan else {}
            incoming_ids = set()
            for index, item in enumerate(stops_payload):
                if not isinstance(item, dict):
                    continue
                stop_id = _int(item.get("id"))
                partner = request.env["res.partner"].sudo().browse(
                    _int(item.get("partner_id"))).exists()
                if not partner:
                    continue
                planned = self._office_parse_datetime(item.get("planned_time"))
                stop_vals = {
                    "partner_id": partner.id,
                    "sequence": (index + 1) * 10,
                    "planned_time": planned,
                    "notes": (item.get("notes") or "").strip() or False,
                }
                if stop_id and stop_id in existing:
                    incoming_ids.add(stop_id)
                    commands.append(Command.update(stop_id, stop_vals))
                else:
                    commands.append(Command.create(stop_vals))
            for stop in plan.stop_ids if plan else []:
                if stop.id not in incoming_ids:
                    commands.append(Command.delete(stop.id))
            vals["stop_ids"] = commands
        try:
            if plan:
                plan.write(vals)
            else:
                plan = Plan.create(vals)
                if not plan.name or plan.name == "New":
                    plan.write({
                        "name": request.env["ir.sequence"].sudo()
                        .next_by_code("vuma.route.plan") or plan.name,
                    })
                plan.action_plan()
            plan.invalidate_recordset()
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({
                "ok": False,
                "error": exc.args[0] if exc.args else str(exc),
            }, 400)
        return _json({"ok": True, "plan": plan._vuma_route_payload()})

    @http.route("/vuma/mobile/office/route-plans/<int:plan_id>/action",
                type="http", auth="public", methods=["POST"], csrf=False)
    def office_route_plan_action(self, plan_id=None, **kwargs):
        error = self._require_office_manager()
        if error:
            return error
        payload = self._payload()
        action = str(payload.get("action") or "").strip().lower()
        plan = request.env["vuma.route.plan"].sudo().browse(
            _int(plan_id)).exists()
        if not plan:
            return _json({"ok": False, "error": _("Route plan not found.")}, 404)
        if plan.company_id.id not in self._office_company_ids():
            return _json({
                "ok": False,
                "error": _("This route belongs to another company."),
            }, 403)
        try:
            if action == "plan":
                plan.action_plan()
            elif action == "start":
                plan.action_start()
            elif action == "complete":
                plan.action_complete()
            elif action == "cancel":
                plan.action_cancel()
            elif action == "reset":
                plan.write({
                    "state": "planned",
                    "started_at": False,
                    "completed_at": False,
                })
                plan.stop_ids.write({
                    "state": "pending",
                    "arrived_at": False,
                    "completed_at": False,
                    "completed_by_id": False,
                })
            else:
                raise UserError(_("Unsupported route action."))
            plan.invalidate_recordset()
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({
                "ok": False,
                "error": exc.args[0] if exc.args else str(exc),
            }, 400)
        return _json({"ok": True, "plan": plan._vuma_route_payload()})

    @http.route("/vuma/mobile/office/customers", type="http", auth="public",
                methods=["GET"], csrf=False)
    def office_customers(self, **kwargs):
        error = self._require_office_manager()
        if error:
            return error
        query = (kwargs.get("query") or "").strip()
        domain = [
            ("customer_rank", ">", 0),
            ("active", "=", True),
            "|", ("company_id", "=", False),
            ("company_id", "in", self._office_company_ids()),
        ]
        if query:
            domain = [*domain, "|", "|", "|", "|",
                      ("name", "ilike", query),
                      ("phone", "ilike", query),
                      ("email", "ilike", query),
                      ("city", "ilike", query),
                      ("vat", "ilike", query)]
        partners = request.env["res.partner"].sudo().search(
            domain, order="name, id", limit=200)
        return _json({"ok": True, "customers": [{
            "id": partner.id,
            "name": partner.name or "",
            "company_name": partner.commercial_company_name or "",
            "city": partner.city or "",
            "address": self._office_address(partner, delivery=True),
            "phone": partner.phone or "",
            "contact_name": (
                partner.vuma_delivery_contact_name or partner.name or ""),
            "contact_phone": (
                partner.vuma_delivery_contact_phone
                or partner.phone or ""),
            "latitude": partner.vuma_route_latitude or 0.0,
            "longitude": partner.vuma_route_longitude or 0.0,
        } for partner in partners]})

    @http.route("/vuma/mobile/office/tracker", type="http", auth="public",
                methods=["GET"], csrf=False)
    def office_tracker(self, **kwargs):
        error = self._require_office_manager()
        if error:
            return error
        Location = request.env["vuma.staff.location"].sudo().with_context(
            allowed_company_ids=self._office_company_ids())
        return _json(Location.vuma_tracker_snapshot())

    @http.route(["/vuma/mobile/location", "/vuma/mobile/locations"],
                type="http", auth="public", methods=["GET", "POST"], csrf=False)
    def location(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        Location = request.env["vuma.staff.location"].sudo()
        if request.httprequest.method == "POST":
            payload = self._payload()
            try:
                ping = Location._vuma_record_ping(
                    user=request.env.user,
                    vals=dict(payload, source=payload.get("source") or "android"))
            except AccessError as exc:
                return _json({
                    "ok": False,
                    "error": exc.args[0] if exc.args else str(exc),
                }, 403)
            except (UserError, ValidationError, ValueError) as exc:
                return _json({
                    "ok": False,
                    "error": exc.args[0] if exc.args else str(exc),
                }, 400)
            return _json({
                "ok": True,
                "location": {
                    "id": ping.id,
                    "user_id": ping.user_id.id,
                    "user_name": ping.user_id.name,
                    "trip_id": ping.trip_id.id or None,
                    "picking_id": ping.picking_id.id or None,
                    "latitude": ping.latitude,
                    "longitude": ping.longitude,
                    "accuracy": ping.accuracy,
                    "speed": ping.speed,
                    "heading": ping.heading,
                    "recorded_at": ping.recorded_at,
                    "source": ping.source,
                },
            })
        permissions = self._permissions()
        domain = [("company_id", "in", self._company_ids())]
        if not permissions["is_manager"]:
            domain.append(("user_id", "=", request.env.user.id))
        elif kwargs.get("user_id"):
            domain.append(("user_id", "=", _int(kwargs.get("user_id"))))
        if kwargs.get("trip_id"):
            domain.append(("trip_id", "=", _int(kwargs.get("trip_id"))))
        if kwargs.get("picking_id"):
            domain.append(("picking_id", "=", _int(kwargs.get("picking_id"))))
        limit = min(200, max(1, _int(kwargs.get("limit"), 50)))
        pings = Location.search(
            domain, order="recorded_at desc, id desc", limit=limit)
        locations = [{
            "id": ping.id,
            "user_id": ping.user_id.id,
            "user_name": ping.user_id.name,
            "trip_id": ping.trip_id.id or None,
            "picking_id": ping.picking_id.id or None,
            "latitude": ping.latitude,
            "longitude": ping.longitude,
            "accuracy": ping.accuracy,
            "speed": ping.speed,
            "heading": ping.heading,
            "recorded_at": ping.recorded_at,
            "source": ping.source,
            "company_id": ping.company_id.id,
        } for ping in pings]
        latest_users = []
        seen = set()
        for ping in pings:
            if ping.user_id.id in seen:
                continue
            seen.add(ping.user_id.id)
            latest_users.append({
                "id": ping.user_id.id,
                "name": ping.user_id.name,
                "latitude": ping.user_id.vuma_last_latitude,
                "longitude": ping.user_id.vuma_last_longitude,
                "accuracy": ping.user_id.vuma_last_location_accuracy,
                "last_seen": ping.user_id.vuma_last_location_at,
                "trip_id": ping.trip_id.id or None,
            })
        return _json({
            "ok": True,
            "locations": locations,
            "latest_users": latest_users,
        })

    # -------------------------------------------------------------- actions
    #: Field actions the mobile app is allowed to raise.  Everything else
    #: stays behind the browser field app, which has its own screens.
    ALLOWED_ACTIONS = (
        "collection", "credit", "location", "signature",
        "delivery_start",
    )

    @http.route("/vuma/mobile/actions", type="http", auth="public",
                methods=["GET", "POST"], csrf=False)
    def actions(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        if request.httprequest.method == "GET":
            return self._list_actions()
        return self._run_actions()

    @http.route("/vuma/mobile/field/trips", type="http", auth="public",
                methods=["GET"], csrf=False)
    def field_trips(self, **kwargs):
        auth_error = self._require_user()
        if auth_error:
            return auth_error
        user = request.env.user
        manager = (
            user.has_group("vuma_retail_ops.group_vuma_ops_manager")
            or user.has_group("vuma_retail_ops.group_vuma_owner")
            or user.has_group("base.group_system")
        )
        domain = [
            ("company_id", "in", self._company_ids()),
            ("state", "not in", ("closed", "cancelled")),
            ("date", ">=", fields.Date.context_today(user) - timedelta(days=7)),
        ]
        if not manager:
            domain.append(("driver_id", "=", user.id))
        trips = request.env["vuma.delivery.trip"].sudo().search(
            domain, order="date desc, id desc", limit=50)
        payload = []
        for trip in trips:
            payload.append({
                "id": trip.id,
                "name": trip.name,
                "date": trip.date,
                "town": trip.town or "",
                "state": trip.state,
                "driver": trip.driver_id.name or "",
                "picking_count": trip.picking_count,
                "pod_pending_count": trip.pod_pending_count,
                "pickings": [{
                    "id": picking.id,
                    "name": picking.name,
                    "partner": picking.partner_id.display_name or "",
                    "address": ", ".join(filter(None, [
                        picking.partner_id.street,
                        picking.partner_id.city,
                        picking.partner_id.zip,
                    ])),
                    "state": picking.state,
                    "pod_state": picking.vuma_pod_state,
                    "delivery_result": picking.vuma_delivery_result,
                } for picking in trip.picking_ids],
            })
        return _json({"ok": True, "trips": payload})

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
