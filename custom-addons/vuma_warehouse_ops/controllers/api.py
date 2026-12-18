# -*- coding: utf-8 -*-
"""Mobile endpoints for receiving, picking, dispatch and stock takes.

All endpoints reuse the same ORM methods as the office screens so business
rules (mandatory photos, quarantine, credit/refund routing) are identical.
"""
import json
from datetime import date, datetime
from decimal import Decimal

from odoo import _, fields, http
from odoo.exceptions import UserError, ValidationError
from odoo.http import Response, request


def _json(data, status=200):
    def default(value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, bytes):
            return value.decode(errors="ignore")
        return str(value)
    return Response(
        json.dumps(data, default=default, ensure_ascii=False),
        status=status,
        content_type="application/json; charset=utf-8",
        headers=[("Cache-Control", "no-store")],
    )


def _payload():
    if "application/json" in (request.httprequest.content_type or ""):
        try:
            data = json.loads(request.httprequest.get_data(as_text=True) or "{}")
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}
    return {key: value for key, value in request.params.items()}


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class VumaWarehouseApi(http.Controller):
    def _auth_error(self):
        user = request.env.user
        if user._is_public():
            return _json({"ok": False, "auth_expired": True,
                          "error": "Not authenticated. Sign in again."}, 401)
        if not user.has_group("base.group_user"):
            return _json({"ok": False, "error": "Internal users only."}, 403)
        return None

    def _can(self, permission):
        user = request.env.user
        if user.has_group("vuma_warehouse_ops.group_vuma_warehouse_manager") \
                or user.has_group("base.group_system") \
                or user.has_group("vuma_retail_ops.group_vuma_ops_manager") \
                or user.has_group("vuma_retail_ops.group_vuma_owner"):
            return True
        if not user.has_group("vuma_warehouse_ops.group_vuma_warehouse_staff"):
            return False
        return permission in ("receiving", "picking", "dispatch", "stocktake")

    def _deny(self, permission):
        return _json({"ok": False, "error": "No %s permission for this user." % permission}, 403)

    @http.route("/vuma/mobile/warehouse/bootstrap", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_bootstrap(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        return _json({
            "ok": True,
            "permissions": {
                name: self._can(name)
                for name in ("receiving", "picking", "dispatch", "stocktake")
            },
            "supplier_payment_basis": request.env.user.has_group(
                "vuma_warehouse_ops.group_vuma_warehouse_staff"),
        })

    # ------------------------------------------------------------- receiving
    def _picking_payload(self, picking):
        return {
            "id": picking.id,
            "name": picking.name,
            "origin": picking.origin or "",
            "partner": picking.partner_id.display_name or "",
            "state": picking.state,
            "scheduled_date": picking.scheduled_date,
            "purchase_id": picking.purchase_id.id or False,
            "purchase_name": picking.purchase_id.name or "",
            "lines": [{
                "id": move.id,
                "product_id": move.product_id.id,
                "product": move.product_id.display_name,
                "barcode": move.product_id.barcode or "",
                "demand_qty": move.product_uom_qty,
                "received_qty": move.quantity,
                "damaged_qty": move.vuma_damaged_qty or 0.0,
                "uom": move.uom_id.name,
                "price_unit": move.price_unit or move.product_id.standard_price,
            } for move in picking.move_ids if move.product_id],
            "issues": [{
                "id": issue.id,
                "name": issue.name,
                "product": issue.product_id.display_name,
                "damaged_qty": issue.damaged_qty,
                "reason": issue.reason,
                "state": issue.state,
                "resolution_type": issue.resolution_type,
                "photo_count": issue.photo_count,
                "return_picking": issue.return_picking_id.name or "",
                "debit_note": issue.debit_note_id.name or "",
                "refund_request": issue.refund_request_id.name or "",
            } for issue in picking.vuma_receipt_issue_ids],
        }

    @http.route("/vuma/mobile/warehouse/receiving", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_receiving(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("receiving"):
            return self._deny("receiving")
        company_ids = request.env.companies.ids
        pickings = request.env["stock.picking"].search([
            ("picking_type_code", "=", "incoming"),
            ("company_id", "in", company_ids),
            ("state", "not in", ("cancel",)),
        ], order="scheduled_date desc, id desc", limit=100)
        return _json({"ok": True, "pickings": [
            self._picking_payload(p) for p in pickings]})

    @http.route("/vuma/mobile/warehouse/receiving/<int:picking_id>/issues",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_receiving_issue(self, picking_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("receiving"):
            return self._deny("receiving")
        payload = _payload()
        picking = request.env["stock.picking"].browse(_int(picking_id))
        if not picking.exists() or picking.picking_type_code != "incoming":
            return _json({"ok": False, "error": "Goods receipt not found."}, 404)
        if picking.company_id.id not in request.env.companies.ids:
            return _json({"ok": False, "error": "Not allowed for this company."}, 403)
        move = request.env["stock.move"].browse(_int(payload.get("move_id")))
        if not move.exists() or move.picking_id != picking:
            return _json({"ok": False, "error": "Receipt line not found."}, 400)
        photos = payload.get("photos") or []
        if not isinstance(photos, list) or not photos:
            return _json({
                "ok": False,
                "error": "At least one damage photo is required.",
            }, 400)
        try:
            issue = request.env["vuma.receipt.issue"].create({
                "picking_id": picking.id,
                "move_id": move.id,
                "product_id": move.product_id.id,
                "uom_id": move.uom_id.id,
                "damaged_qty": _number(payload.get("damaged_qty")),
                "short_qty": _number(payload.get("short_qty")),
                "reason": (payload.get("reason") or "").strip() or _("Damaged on receipt"),
                "notes": payload.get("notes") or False,
                "disposition": payload.get("disposition") or "quarantine",
                "bill_id": _int(payload.get("bill_id")) or False,
                "unit_price": _number(payload.get("unit_price")) if payload.get("unit_price") else move.price_unit or move.product_id.standard_price,
            })
            for index, photo in enumerate(photos):
                if isinstance(photo, dict):
                    data = photo.get("data") or photo.get("base64") or ""
                    name = photo.get("name") or "damage-%s-%s.jpg" % (issue.id, index + 1)
                else:
                    data = photo
                    name = "damage-%s-%s.jpg" % (issue.id, index + 1)
                issue.action_attach_photo(name, data)
            if payload.get("submit", True):
                issue.action_submit()
            if payload.get("received_qty") is not None and picking.state != "done":
                self._receive_picking(picking, move, _number(payload.get("received_qty")))
            if payload.get("create_return"):
                issue._create_quarantine_transfer()
                if picking.state == "done":
                    issue.action_create_return()
            if payload.get("create_resolution") and picking.state == "done":
                issue.action_create_resolution()
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "issue": self._issue_payload(issue)})

    def _receive_picking(self, picking, move, received_qty):
        """Set accepted quantity on one line and validate the receipt."""
        if picking.state == "draft":
            picking.action_confirm()
        if picking.state in ("confirmed", "partially_available"):
            picking.action_assign()
        for line in picking.move_ids:
            if line == move:
                line.write({
                    'quantity': max(0.0, received_qty),
                    'picked': True,
                })
            elif line.state not in ("done", "cancel"):
                line.write({
                    'quantity': line.product_uom_qty,
                    'picked': True,
                })
        picking.with_context(skip_backorder=True, cancel_backorder=True).button_validate()

    def _issue_payload(self, issue):
        return {
            "id": issue.id,
            "name": issue.name,
            "picking_id": issue.picking_id.id,
            "purchase_id": issue.purchase_id.id or False,
            "product_id": issue.product_id.id,
            "damaged_qty": issue.damaged_qty,
            "reason": issue.reason,
            "state": issue.state,
            "resolution_type": issue.resolution_type,
            "amount": issue.amount,
            "photo_count": issue.photo_count,
            "photos": [{
                "id": photo.id,
                "name": photo.name,
                "url": "/web/image/ir.attachment/%s/datas" % photo.id,
            } for photo in issue.photo_ids],
            "quarantine_picking": issue.quarantine_picking_id.name or "",
            "return_picking": issue.return_picking_id.name or "",
            "return_picking_id": issue.return_picking_id.id or False,
            "debit_note": issue.debit_note_id.name or "",
            "refund_request": issue.refund_request_id.name or "",
        }

    @http.route("/vuma/mobile/warehouse/issues/<int:issue_id>/return",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_issue_return(self, issue_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("receiving"):
            return self._deny("receiving")
        issue = request.env["vuma.receipt.issue"].browse(_int(issue_id))
        if not issue.exists():
            return _json({"ok": False, "error": "Issue not found."}, 404)
        try:
            if not issue.return_picking_id:
                issue.action_create_return()
            if not (issue.debit_note_id or issue.refund_request_id):
                issue.action_create_resolution()
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "issue": self._issue_payload(issue)})

    # --------------------------------------------------------------- picking
    def _slip_payload(self, slip, with_lines=True):
        data = {
            "id": slip.id,
            "name": slip.name,
            "date": slip.date,
            "state": slip.state,
            "progress": slip.progress,
            "line_count": slip.line_count,
            "picked_count": slip.picked_count,
            "short_count": slip.short_count,
            "note": slip.note or "",
        }
        if with_lines:
            data["lines"] = [{
                "id": line.id,
                "product_id": line.product_id.id,
                "product": line.product_id.display_name,
                "barcode": line.product_barcode or "",
                "demand_qty": line.demand_qty,
                "picked_qty": line.picked_qty,
                "is_picked": line.is_picked,
                "is_short": line.is_short,
                "uom": line.product_uom_id.name,
                "source": line.source_label or "",
            } for line in slip.line_ids]
        return data

    @http.route("/vuma/mobile/warehouse/picking", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_picking(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("picking"):
            return self._deny("picking")
        slips = request.env["vuma.picking.slip"].search([
            ("company_id", "in", request.env.companies.ids),
            ("state", "!=", "done"),
        ], order="date desc, id desc", limit=100)
        return _json({"ok": True, "slips": [
            self._slip_payload(s) for s in slips]})

    @http.route("/vuma/mobile/warehouse/picking/<int:slip_id>/lines",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_picking_lines(self, slip_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("picking"):
            return self._deny("picking")
        payload = _payload()
        slip = request.env["vuma.picking.slip"].browse(_int(slip_id))
        if not slip.exists() or slip.state == "done":
            return _json({"ok": False, "error": "Picking slip is not open."}, 400)
        try:
            for item in payload.get("lines") or []:
                line = slip.line_ids.filtered(
                    lambda l: l.id == _int(item.get("line_id")))[:1]
                if not line:
                    continue
                vals = {}
                if "picked_qty" in item:
                    vals["picked_qty"] = max(0.0, _number(item.get("picked_qty")))
                if "is_picked" in item:
                    vals["is_picked"] = bool(item.get("is_picked"))
                if vals:
                    line.write(vals)
            if slip.state == "draft":
                slip.action_start()
            if payload.get("finish"):
                slip.action_finish()
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "slip": self._slip_payload(slip)})

    # -------------------------------------------------------------- dispatch
    def _trip_payload(self, trip, with_pickings=True):
        data = {
            "id": trip.id,
            "name": trip.name,
            "date": trip.date,
            "town": trip.town or "",
            "state": trip.state,
            "driver": trip.driver_id.name or "",
            "picking_count": trip.picking_count,
            "pod_pending_count": trip.pod_pending_count,
        }
        if with_pickings:
            data["pickings"] = [{
                "id": p.id,
                "name": p.name,
                "partner": p.partner_id.display_name or "",
                "address": ", ".join(filter(None, [
                    p.partner_id.street, p.partner_id.city, p.partner_id.zip])),
                "state": p.state,
                "pod_state": p.vuma_pod_state,
                "delivery_result": p.vuma_delivery_result,
                "route_sequence": p.vuma_route_sequence,
                "has_pod_photo": bool(p.vuma_pod_photo),
            } for p in trip.picking_ids.sorted("vuma_route_sequence")]
        return data

    @http.route("/vuma/mobile/warehouse/dispatch", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_dispatch(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("dispatch"):
            return self._deny("dispatch")
        trips = request.env["vuma.delivery.trip"].search([
            ("company_id", "in", request.env.companies.ids),
            ("state", "not in", ("closed", "cancelled")),
        ], order="date desc, id desc", limit=50)
        return _json({"ok": True, "trips": [
            self._trip_payload(t) for t in trips]})

    @http.route("/vuma/mobile/warehouse/dispatch/picking/<int:picking_id>/pod",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_dispatch_pod(self, picking_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("dispatch"):
            return self._deny("dispatch")
        payload = _payload()
        picking = request.env["stock.picking"].browse(_int(picking_id))
        if not picking.exists() or picking.picking_type_code != "outgoing":
            return _json({"ok": False, "error": "Delivery not found."}, 404)
        try:
            picking.action_vuma_capture_pod({
                "name": payload.get("name") or "",
                "signature": payload.get("signature") or "",
                "photo": payload.get("photo") or False,
                "latitude": _number(payload.get("latitude")),
                "longitude": _number(payload.get("longitude")),
                "notes": payload.get("notes") or "",
                "result": payload.get("result") or "full",
                "damage": bool(payload.get("damage")),
                "id_number": payload.get("id_number") or "",
            })
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "picking": {
            "id": picking.id,
            "name": picking.name,
            "pod_state": picking.vuma_pod_state,
            "delivery_result": picking.vuma_delivery_result,
        }})

    # ------------------------------------------------------------ stock take
    def _count_payload(self, count, with_lines=False):
        data = {
            "id": count.id,
            "name": count.name,
            "date": count.date,
            "state": count.state,
            "warehouse": count.warehouse_id.name,
            "location": count.location_id.complete_name or "",
            "count_type": count.count_type,
            "line_count": count.line_count,
            "counted_count": count.counted_count,
            "difference_count": count.difference_count,
            "difference_value": count.difference_value,
        }
        if with_lines:
            data["lines"] = [{
                "id": line.id,
                "product_id": line.product_id.id,
                "product": line.product_id.display_name,
                "barcode": line.product_id.barcode or "",
                "location": line.location_id.complete_name or "",
                "system_qty": line.system_qty,
                "counted_qty": line.counted_qty,
                "difference": line.difference,
                "is_counted": line.is_counted,
                "reason": line.reason or "",
                "uom": line.uom_id.name,
            } for line in count.line_ids]
        return data

    @http.route("/vuma/mobile/warehouse/stockcounts", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_stockcounts(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        counts = request.env["vuma.stock.count"].search([
            ("company_id", "in", request.env.companies.ids),
            ("state", "!=", "cancelled"),
        ], order="date desc, id desc", limit=50)
        return _json({"ok": True, "counts": [
            self._count_payload(c, with_lines=True) for c in counts]})

    @http.route("/vuma/mobile/warehouse/stockcounts", type="http", auth="public",
                methods=["POST"], csrf=False)
    def warehouse_stockcount_create(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        payload = _payload()
        warehouse = request.env["stock.warehouse"].search([
            ("company_id", "in", request.env.companies.ids)], limit=1)
        if not warehouse:
            return _json({"ok": False, "error": "No warehouse configured."}, 400)
        location = request.env["stock.location"].browse(
            _int(payload.get("location_id"))) or warehouse.lot_stock_id
        try:
            count = request.env["vuma.stock.count"].create({
                "company_id": warehouse.company_id.id,
                "warehouse_id": warehouse.id,
                "location_id": location.id,
                "count_type": payload.get("count_type") or "full",
                "notes": payload.get("notes") or False,
            })
            count.action_load_quants()
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "count": self._count_payload(count, with_lines=True)})

    @http.route("/vuma/mobile/warehouse/stockcounts/<int:count_id>/lines",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_stockcount_lines(self, count_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        payload = _payload()
        count = request.env["vuma.stock.count"].browse(_int(count_id))
        if not count.exists() or count.state not in ("draft", "counting"):
            return _json({"ok": False, "error": "Stock take is not open for counting."}, 400)
        try:
            for item in payload.get("lines") or []:
                line = count.line_ids.filtered(
                    lambda l: l.id == _int(item.get("line_id"))) [:1]
                if not line:
                    continue
                vals = {}
                if "counted_qty" in item:
                    vals["counted_qty"] = max(0.0, _number(item.get("counted_qty")))
                    vals["is_counted"] = True
                if "is_counted" in item:
                    vals["is_counted"] = bool(item.get("is_counted"))
                if item.get("reason"):
                    vals["reason"] = item.get("reason")
                if vals:
                    line.write(vals)
            if payload.get("submit"):
                count.action_submit()
        except (UserError, ValidationError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "count": self._count_payload(count, with_lines=True)})

    @http.route("/vuma/mobile/warehouse/stockcounts/<int:count_id>/approve",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_stockcount_approve(self, count_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        count = request.env["vuma.stock.count"].browse(_int(count_id))
        if not count.exists():
            return _json({"ok": False, "error": "Stock take not found."}, 404)
        try:
            count.action_approve()
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "count": self._count_payload(count, with_lines=True)})

    # -------------------------------------------------------- stock capture
    @http.route("/vuma/mobile/warehouse/stock/locations", type="http",
                auth="public", methods=["GET"], csrf=False)
    def warehouse_stock_locations(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        company_ids = request.env.user.company_ids.ids
        locations = request.env["stock.location"].sudo().search([
            ("usage", "=", "internal"),
            ("company_id", "in", company_ids),
        ], order="complete_name, id", limit=300)
        warehouses = request.env["stock.warehouse"].sudo().search([
            ("company_id", "in", company_ids),
        ])
        lot_stock_ids = set(warehouses.mapped("lot_stock_id").ids)
        current_company = request.env.company
        ordered = locations.sorted(
            lambda location: (
                location.company_id != current_company,
                location.complete_name or location.name or "",
            ))
        return _json({"ok": True, "locations": [{
            "id": location.id,
            "name": location.complete_name or location.name,
            "short_name": location.name,
            "warehouse_id": location.warehouse_id.id or None,
            "warehouse_name": location.warehouse_id.name or "",
            "company_id": location.company_id.id or None,
            "company_name": location.company_id.name or "",
            "is_warehouse_stock": location.id in lot_stock_ids,
        } for location in ordered]})

    @http.route("/vuma/mobile/warehouse/stock/products", type="http",
                auth="public", methods=["GET"], csrf=False)
    def warehouse_stock_products(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        query = (kwargs.get("query") or "").strip()
        company_ids = request.env.user.company_ids.ids
        domain = [
            ("active", "=", True),
            ("is_storable", "=", True),
            "|", ("company_id", "=", False), ("company_id", "in", company_ids),
        ]
        if query:
            domain = [*domain, "|", "|",
                      ("name", "ilike", query),
                      ("default_code", "ilike", query),
                      ("barcode", "ilike", query)]
        products = request.env["product.product"].sudo().with_company(
            request.env.company).search(
                domain, order="name, id", limit=80)
        return _json({"ok": True, "products": [{
            "id": product.id,
            "name": product.display_name,
            "code": product.default_code or "",
            "barcode": product.barcode or "",
            "uom": product.uom_id.name,
            "on_hand": _number(product.qty_available),
            "tracking": product.tracking or "none",
        } for product in products]})

    @http.route("/vuma/mobile/warehouse/stock/capture", type="http",
                auth="public", methods=["POST"], csrf=False)
    def warehouse_stock_capture(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        payload = _payload()
        product = request.env["product.product"].sudo().browse(
            _int(payload.get("product_id"))).exists()
        if not product or not product.is_storable:
            return _json({
                "ok": False,
                "error": "Choose a stock item to capture stock for.",
            }, 400)
        location = request.env["stock.location"].sudo().browse(
            _int(payload.get("location_id"))).exists()
        if not location or location.usage != "internal":
            return _json({
                "ok": False,
                "error": "Choose a stock location.",
            }, 400)
        company_ids = set(request.env.user.company_ids.ids)
        if location.company_id.id not in company_ids:
            return _json({
                "ok": False,
                "error": "That stock location belongs to another company.",
            }, 403)
        if product.company_id and product.company_id.id != location.company_id.id:
            return _json({
                "ok": False,
                "error": "%s belongs to %s, not %s." % (
                    product.display_name, product.company_id.name,
                    location.company_id.name),
            }, 400)
        if (product.tracking or "none") != "none":
            return _json({
                "ok": False,
                "error": "Use a stock take for lot/serial tracked items.",
            }, 400)
        quantity = _number(payload.get("quantity"))
        mode = (payload.get("mode") or "add").strip().lower()
        if mode not in ("add", "remove", "set"):
            return _json({"ok": False, "error": "Unknown stock capture mode."}, 400)
        if mode in ("add", "remove") and quantity <= 0:
            return _json({
                "ok": False,
                "error": "Enter a quantity greater than zero.",
            }, 400)
        if quantity < 0:
            return _json({
                "ok": False, "error": "Quantity cannot be negative.",
            }, 400)
        note = (payload.get("note") or "").strip() or "Vuma stock capture"
        try:
            Quant = request.env["stock.quant"].sudo().with_company(
                location.company_id).with_context(
                    inventory_mode=True, inventory_name=note)
            quant = Quant.search([
                ("product_id", "=", product.id),
                ("location_id", "=", location.id),
                ("lot_id", "=", False),
                ("owner_id", "=", False),
            ], limit=1)
            before = quant.quantity if quant else 0.0
            if mode == "add":
                target = before + quantity
            elif mode == "remove":
                target = before - quantity
            else:
                target = quantity
            if target < 0:
                return _json({
                    "ok": False,
                    "error": "Cannot remove more stock than is on hand (%.2f %s)." % (
                        before, product.uom_id.name),
                }, 400)
            if quant:
                quant.inventory_quantity = target
                quant.action_apply_inventory()
            else:
                quant = Quant.create({
                    "product_id": product.id,
                    "location_id": location.id,
                    "inventory_quantity": target,
                })
                quant.action_apply_inventory()
            quant.invalidate_recordset()
            new_qty = quant.quantity
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({
            "ok": True,
            "product_id": product.id,
            "product": product.display_name,
            "location_id": location.id,
            "location": location.complete_name or location.name,
            "uom": product.uom_id.name,
            "before_qty": before,
            "quantity": quantity,
            "mode": mode,
            "new_qty": new_qty,
        })
