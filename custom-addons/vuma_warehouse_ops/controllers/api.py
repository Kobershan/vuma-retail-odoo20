# -*- coding: utf-8 -*-
"""Mobile endpoints for receiving, picking, dispatch and stock takes.

All endpoints reuse the same ORM methods as the office screens so business
rules (mandatory photos, quarantine, credit/refund routing) are identical.
"""
import json
from datetime import date, datetime
from decimal import Decimal

from odoo import _, fields, http
from odoo.exceptions import AccessError, UserError, ValidationError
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

    def _is_manager(self):
        user = request.env.user
        return (
            user.has_group("vuma_warehouse_ops.group_vuma_warehouse_manager")
            or user.has_group("base.group_system")
            or user.has_group("vuma_retail_ops.group_vuma_ops_manager")
            or user.has_group("vuma_retail_ops.group_vuma_owner")
        )

    def _can(self, permission):
        user = request.env.user
        if self._is_manager():
            return True
        row = request.env["vuma.warehouse.permission"].sudo().search([
            ("user_id", "=", user.id)], limit=1)
        if row:
            return bool(row[permission])
        return user.has_group(
            "vuma_warehouse_ops.group_vuma_warehouse_staff")

    def _deny(self, permission):
        return _json({"ok": False, "error": "No %s permission for this user." % permission}, 403)

    def _company(self):
        """The company the tablet selected, validated against the user."""
        user = request.env.user
        allowed = request.env["res.company"].sudo().browse(
            user.company_ids.ids).exists()
        raw = (request.httprequest.headers.get("X-Vuma-Company-Id")
               or request.params.get("company_id"))
        if not raw and request.httprequest.method != "GET":
            raw = _payload().get("company_id")
        if raw:
            company = request.env["res.company"].sudo().browse(
                _int(raw)).exists()
            if company and company in allowed:
                return company
        current = request.env.company
        if current in allowed:
            return current
        return allowed[:1] or current

    def _company_options(self):
        companies = request.env["res.company"].sudo().browse(
            request.env.user.company_ids.ids).exists()
        return [{"id": company.id, "name": company.name}
                for company in companies.sorted("name")]

    def _pack_rows(self, product):
        template = product.product_tmpl_id
        packs = []
        if "vuma_pack_line_ids" in template._fields:
            for pack in template.vuma_pack_line_ids.sorted(
                    lambda line: (line.sequence, line.id)):
                variant = (
                    product if product in pack.product_ids
                    else (pack.product_ids[:1] or product))
                name = getattr(pack, "name", "") or ""
                if hasattr(pack, "_vuma_pack_name"):
                    name = pack._vuma_pack_name() or name
                packs.append({
                    "variant_id": variant.id,
                    "name": name or _("Pack"),
                    "barcode": variant.barcode or pack.barcode or "",
                    "units_per_pack": _number(
                        getattr(variant, "vuma_units_per_pack", 0.0)
                        or pack.units_per_pack or 1.0),
                    "sequence": pack.sequence or 0,
                })
        if not packs:
            packs.append({
                "variant_id": product.id,
                "name": _("Loose"),
                "barcode": product.barcode or "",
                "units_per_pack": 1.0,
                "sequence": 0,
            })
        return packs

    def _line_pack_info(self, line):
        product = line.product_id
        template = product.product_tmpl_id
        pack_name = ""
        sequence = 0
        units = 1.0
        pack = getattr(product, "vuma_pack_size_id", False)
        if pack:
            pack_name = pack.name or ""
            sequence = pack.sequence or 0
        if "vuma_pack_line_ids" in template._fields:
            for row in template.vuma_pack_line_ids.sorted(
                    lambda item: (item.sequence, item.id)):
                if product in row.product_ids:
                    row_name = getattr(row, "name", "") or ""
                    if hasattr(row, "_vuma_pack_name"):
                        row_name = row._vuma_pack_name() or row_name
                    pack_name = row_name or pack_name
                    sequence = row.sequence or sequence
                    units = _number(row.units_per_pack) or units
                    break
        units = _number(
            getattr(product, "vuma_units_per_pack", 0.0)) or units or 1.0
        if not pack_name:
            pack_name = _("Loose")
        return pack_name, sequence, units

    @http.route("/vuma/mobile/warehouse/bootstrap", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_bootstrap(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        company = self._company()
        return _json({
            "ok": True,
            "permissions": {
                name: self._can(name)
                for name in ("receiving", "picking", "dispatch", "stocktake")
            },
            "companies": self._company_options(),
            "current_company_id": company.id,
            "can_approve_stocktake": self._is_manager(),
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
                "packs": self._pack_rows(move.product_id),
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
        company = self._company()
        pickings = request.env["stock.picking"].sudo().with_company(
            company).search([
                ("picking_type_code", "=", "incoming"),
                ("company_id", "=", company.id),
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
        company = self._company()
        picking = request.env["stock.picking"].sudo().with_company(
            company).browse(_int(picking_id))
        if not picking.exists() or picking.picking_type_code != "incoming":
            return _json({"ok": False, "error": "Goods receipt not found."}, 404)
        if picking.company_id != company:
            return _json({"ok": False, "error": "Not allowed for this company."}, 403)
        move = request.env["stock.move"].sudo().browse(_int(payload.get("move_id")))
        if not move.exists() or move.picking_id != picking:
            return _json({"ok": False, "error": "Receipt line not found."}, 400)
        photos = payload.get("photos") or []
        if not isinstance(photos, list) or not photos:
            return _json({
                "ok": False,
                "error": "At least one damage photo is required.",
            }, 400)
        try:
            issue = request.env["vuma.receipt.issue"].sudo().with_company(
                company).create({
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

    @http.route("/vuma/mobile/warehouse/receiving/<int:picking_id>/submit",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_receiving_submit(self, picking_id=None, **kwargs):
        """Save every adjusted line on a goods receipt in one transaction.

        The tablet keeps the accepted, damaged and short quantities for each
        line so moving between lines never wipes an earlier entry.
        """
        error = self._auth_error()
        if error:
            return error
        if not self._can("receiving"):
            return self._deny("receiving")
        company = self._company()
        payload = _payload()
        picking = request.env["stock.picking"].sudo().with_company(
            company).browse(_int(picking_id))
        if not picking.exists() or picking.picking_type_code != "incoming":
            return _json({"ok": False, "error": "Goods receipt not found."}, 404)
        if picking.company_id != company:
            return _json({"ok": False, "error": "Not allowed for this company."}, 403)
        items = payload.get("lines") or []
        if not isinstance(items, list) or not items:
            return _json({"ok": False, "error": "No receipt lines supplied."}, 400)
        moves = {move.id: move for move in picking.move_ids if move.product_id}
        prepared = []
        for item in items:
            if not isinstance(item, dict):
                return _json({"ok": False, "error": "Invalid receipt line."}, 400)
            move = moves.get(_int(item.get("move_id")))
            if not move:
                return _json({
                    "ok": False, "error": "Receipt line not found."}, 400)
            demand = move.product_uom_qty or 0.0
            accepted = _number(item.get("received_qty"), demand)
            if accepted < 0:
                return _json({
                    "ok": False,
                    "error": "%s cannot have a negative received quantity." % (
                        move.product_id.display_name),
                }, 400)
            damaged = _number(item.get("damaged_qty"))
            if damaged < 0:
                return _json({
                    "ok": False,
                    "error": "Damaged quantity cannot be negative."}, 400)
            if "short_qty" in item:
                short = max(0.0, _number(item.get("short_qty")))
            else:
                short = max(0.0, demand - accepted - damaged)
            reason = (item.get("reason") or "").strip()
            photos = item.get("photos") or []
            if damaged > 0 or short > 0:
                if not reason:
                    return _json({
                        "ok": False,
                        "error": "Enter a reason for the shortage or damage on %s." % (
                            move.product_id.display_name),
                    }, 400)
                if not isinstance(photos, list) or not photos:
                    return _json({
                        "ok": False,
                        "error": "Take at least one photo for the shortage or damage on %s." % (
                            move.product_id.display_name),
                    }, 400)
            prepared.append((move, accepted, damaged, short, reason, photos, item))
        try:
            if picking.state == "draft":
                picking.action_confirm()
            if picking.state in ("confirmed", "partially_available"):
                picking.action_assign()
            Issue = request.env["vuma.receipt.issue"].sudo().with_company(company)
            issues = request.env["vuma.receipt.issue"]
            listed_ids = set()
            for move, accepted, damaged, short, reason, photos, item in prepared:
                listed_ids.add(move.id)
                move.write({
                    "quantity": max(0.0, accepted),
                    "picked": True,
                })
                if damaged > 0 or short > 0:
                    issue = Issue.create({
                        "picking_id": picking.id,
                        "move_id": move.id,
                        "product_id": move.product_id.id,
                        "uom_id": move.uom_id.id,
                        "damaged_qty": damaged,
                        "short_qty": short,
                        "reason": reason or _("Short or damaged on receipt"),
                        "notes": item.get("notes") or False,
                        "disposition": item.get("disposition") or "quarantine",
                        "bill_id": _int(item.get("bill_id")) or False,
                        "unit_price": (
                            _number(item.get("unit_price"))
                            if item.get("unit_price") else
                            move.price_unit or move.product_id.standard_price),
                    })
                    for index, photo in enumerate(photos):
                        if isinstance(photo, dict):
                            data = photo.get("data") or photo.get("base64") or ""
                            name = photo.get("name") or "damage-%s-%s.jpg" % (
                                issue.id, index + 1)
                        else:
                            data = photo
                            name = "damage-%s-%s.jpg" % (issue.id, index + 1)
                        issue.action_attach_photo(name, data)
                    if payload.get("submit", True):
                        issue.action_submit()
                    issues |= issue
            for line in picking.move_ids:
                if line.id in listed_ids or line.state in ("done", "cancel"):
                    continue
                line.write({
                    "quantity": line.product_uom_qty,
                    "picked": True,
                })
            picking.with_context(
                skip_backorder=True, cancel_backorder=True).button_validate()
            if payload.get("create_return", True):
                for issue in issues.filtered(lambda record: record.damaged_qty > 0):
                    issue._create_quarantine_transfer()
                    if picking.state == "done":
                        issue.action_create_return()
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({
            "ok": True,
            "issues": [self._issue_payload(issue) for issue in issues],
            "picking": {
                "id": picking.id,
                "name": picking.name,
                "state": picking.state,
            },
        })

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
        company = self._company()
        slips = request.env["vuma.picking.slip"].sudo().with_company(
            company).search([
                ("company_id", "=", company.id),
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
        company = self._company()
        slip = request.env["vuma.picking.slip"].sudo().with_company(
            company).browse(_int(slip_id))
        if not slip.exists() or slip.state == "done":
            return _json({"ok": False, "error": "Picking slip is not open."}, 400)
        if slip.company_id != company:
            return _json({"ok": False, "error": "Not allowed for this company."}, 403)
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
        company = self._company()
        trips = request.env["vuma.delivery.trip"].sudo().with_company(
            company).search([
                ("company_id", "=", company.id),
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
        company = self._company()
        picking = request.env["stock.picking"].sudo().with_company(
            company).browse(_int(picking_id))
        if not picking.exists() or picking.picking_type_code != "outgoing":
            return _json({"ok": False, "error": "Delivery not found."}, 404)
        if picking.company_id != company:
            return _json({"ok": False, "error": "Not allowed for this company."}, 403)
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
        state = count.state
        data = {
            "id": count.id,
            "name": count.name,
            "date": count.date,
            "state": state,
            "company_id": count.company_id.id,
            "company_name": count.company_id.name or "",
            "warehouse_id": count.warehouse_id.id or False,
            "warehouse": count.warehouse_id.name or "",
            "location_id": count.location_id.id or False,
            "location": count.location_id.complete_name or "",
            "count_type": count.count_type,
            "supplier_id": count.supplier_id.id or False,
            "supplier_name": count.supplier_id.name or "",
            "department_id": count.department_id.id or False,
            "department_name": count.department_id.name or "",
            "product_category_id": count.product_category_id.id or False,
            "product_category_name": count.product_category_id.name or "",
            "product_id": count.product_id.id or False,
            "product_name": count.product_id.display_name or "",
            "lot_id": count.lot_id.id or False,
            "lot_name": count.lot_id.name or "",
            "notes": count.notes or "",
            "line_count": count.line_count,
            "counted_count": count.counted_count,
            "difference_count": count.difference_count,
            "needs_recount_count": count.needs_recount_count,
            "difference_value": count.difference_value,
        }
        if with_lines:
            show_values = state == "approved"
            lines = []
            for line in count.line_ids:
                pack_name, pack_sequence, units_per_pack = \
                    self._line_pack_info(line)
                row = {
                    "id": line.id,
                    "product_id": line.product_id.id,
                    "template_id": line.product_id.product_tmpl_id.id,
                    "template_name": line.product_id.product_tmpl_id.display_name,
                    "product": line.product_id.display_name,
                    "barcode": line.product_id.barcode or "",
                    "pack_name": pack_name,
                    "pack_sequence": pack_sequence,
                    "units_per_pack": units_per_pack,
                    "location": line.location_id.complete_name or "",
                    "lot_id": line.lot_id.id or False,
                    "lot_name": line.lot_id.name or "",
                    "counted_qty": line.counted_qty,
                    "recount_qty": line.recount_qty,
                    "is_counted": line.is_counted,
                    "is_recounted": line.is_recounted,
                    "needs_recount": bool(line.difference) and not line.is_recounted,
                    "reason": line.reason or "",
                    "uom": line.uom_id.name,
                }
                if show_values:
                    row.update({
                        "system_qty": line.system_qty,
                        "difference": line.difference,
                        "value_difference": line.value_difference,
                        "cost": line.cost,
                    })
                elif state in ("pending", "recount"):
                    # Keep the blind count blind: only reveal the system
                    # quantity on the approved variance report.
                    row.update({
                        "system_qty": 0.0,
                        "difference": 0.0,
                        "value_difference": 0.0,
                    })
                else:
                    row.update({
                        "system_qty": 0.0,
                        "difference": 0.0,
                        "value_difference": 0.0,
                    })
                lines.append(row)
            data["lines"] = lines
        return data

    @http.route("/vuma/mobile/warehouse/stockcounts", type="http", auth="public",
                methods=["GET"], csrf=False)
    def warehouse_stockcounts(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        company = self._company()
        counts = request.env["vuma.stock.count"].sudo().with_company(
            company).search([
                ("company_id", "=", company.id),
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
        company = self._company()
        warehouse = request.env["stock.warehouse"].sudo().with_company(
            company).search([("company_id", "=", company.id)], limit=1)
        if not warehouse:
            return _json({"ok": False, "error": "No warehouse configured."}, 400)
        location = request.env["stock.location"].sudo().browse(
            _int(payload.get("location_id"))).exists()
        if location:
            if location.usage != "internal" or location.company_id != company:
                return _json({
                    "ok": False,
                    "error": "Choose a stock location for this company."}, 400)
        else:
            location = warehouse.lot_stock_id
        if location.warehouse_id:
            warehouse = location.warehouse_id
        vals = {
            "company_id": company.id,
            "warehouse_id": warehouse.id,
            "location_id": location.id,
            "count_type": payload.get("count_type") or "full",
            "notes": payload.get("notes") or False,
        }
        for key, field_name in (
                ("supplier_id", "supplier_id"),
                ("department_id", "department_id"),
                ("product_category_id", "product_category_id"),
                ("product_id", "product_id"),
                ("lot_id", "lot_id")):
            if payload.get(key):
                vals[field_name] = _int(payload.get(key))
        try:
            Count = request.env["vuma.stock.count"].sudo().with_company(company)
            count = Count.create(vals)
            count.action_load_quants()
            count.invalidate_recordset()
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
        company = self._company()
        Count = request.env["vuma.stock.count"].sudo().with_company(company)
        count = Count.browse(_int(count_id))
        if not count.exists() or count.company_id != company:
            return _json({"ok": False, "error": "Stock take not found."}, 404)
        if count.state not in ("draft", "counting", "recount"):
            return _json({
                "ok": False,
                "error": "Stock take is not open for counting."}, 400)
        try:
            for item in payload.get("lines") or []:
                line = count.line_ids.filtered(
                    lambda l: l.id == _int(item.get("line_id"))) [:1]
                if not line:
                    continue
                vals = {}
                if count.state == "recount" or "recount_qty" in item:
                    if "recount_qty" in item:
                        vals["recount_qty"] = max(
                            0.0, _number(item.get("recount_qty")))
                        vals["is_recounted"] = bool(
                            item.get("is_recounted", True))
                    if "is_recounted" in item:
                        vals["is_recounted"] = bool(item.get("is_recounted"))
                if count.state != "recount":
                    if "counted_qty" in item:
                        vals["counted_qty"] = max(
                            0.0, _number(item.get("counted_qty")))
                        vals["is_counted"] = True
                    if "is_counted" in item:
                        vals["is_counted"] = bool(item.get("is_counted"))
                    if "reason" in item:
                        vals["reason"] = item.get("reason") or False
                if vals:
                    line.sudo().write(vals)
            if count.state == "draft":
                count.write({"state": "counting"})
            if payload.get("submit"):
                if count.state == "recount":
                    count.action_submit()
                else:
                    count.action_submit_count()
            count.invalidate_recordset()
        except (UserError, ValidationError, AccessError) as exc:
            request.env.cr.rollback()
            return _json({"ok": False, "error": str(exc)}, 400)
        return _json({"ok": True, "count": self._count_payload(count, with_lines=True)})

    @http.route("/vuma/mobile/warehouse/stockcounts/<int:count_id>/reset",
                type="http", auth="public", methods=["POST"], csrf=False)
    def warehouse_stockcount_reset(self, count_id=None, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        company = self._company()
        Count = request.env["vuma.stock.count"].sudo().with_company(company)
        count = Count.browse(_int(count_id))
        if not count.exists() or count.company_id != company:
            return _json({"ok": False, "error": "Stock take not found."}, 404)
        if count.state not in ("draft", "counting", "recount"):
            return _json({
                "ok": False,
                "error": "Only an open stock take can be reset."}, 400)
        try:
            count.line_ids.sudo().write({
                "counted_qty": 0.0,
                "is_counted": False,
                "reason": False,
                "recount_qty": 0.0,
                "is_recounted": False,
                "counted_by_id": False,
                "recounted_by_id": False,
            })
            count.write({"state": "counting"})
            count.invalidate_recordset()
        except (UserError, ValidationError, AccessError) as exc:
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
        if not self._is_manager():
            return _json({
                "ok": False,
                "error": "Only a manager can approve and adjust a stock take."}, 403)
        company = self._company()
        count = request.env["vuma.stock.count"].with_company(company).browse(
            _int(count_id))
        if not count.exists() or count.company_id != company:
            return _json({"ok": False, "error": "Stock take not found."}, 404)
        try:
            count.sudo().action_approve()
            count.invalidate_recordset()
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
        company = self._company()
        locations = request.env["stock.location"].sudo().with_company(
            company).search([
                ("usage", "=", "internal"),
                ("company_id", "=", company.id),
            ], order="complete_name, id", limit=300)
        warehouses = request.env["stock.warehouse"].sudo().search([
            ("company_id", "=", company.id)])
        lot_stock_ids = set(warehouses.mapped("lot_stock_id").ids)
        ordered = locations.sorted(
            lambda location: (
                location.id not in lot_stock_ids,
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
        company = self._company()
        domain = [
            ("active", "=", True),
            "|", ("company_id", "=", False),
            ("company_id", "=", company.id),
        ]
        Product = request.env["product.product"].sudo().with_company(company)
        if "is_storable" in Product._fields:
            domain.append(("is_storable", "=", True))
        else:
            domain.append(("type", "=", "consu"))
        if query:
            domain = [*domain, "|", "|",
                      ("name", "ilike", query),
                      ("default_code", "ilike", query),
                      ("barcode", "ilike", query)]
        products = Product.search(domain, order="name, id", limit=120)
        return _json({"ok": True, "products": [{
            "id": product.id,
            "name": product.display_name,
            "code": product.default_code or "",
            "barcode": product.barcode or "",
            "uom": product.uom_id.name,
            "on_hand": _number(product.qty_available),
            "tracking": product.tracking or "none",
            "packs": self._pack_rows(product),
        } for product in products]})

    @http.route("/vuma/mobile/warehouse/stock/filters", type="http",
                auth="public", methods=["GET"], csrf=False)
    def warehouse_stock_filters(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        company = self._company()
        Product = request.env["product.product"].sudo().with_company(company)
        domain = [
            ("active", "=", True),
            "|", ("company_id", "=", False),
            ("company_id", "=", company.id),
        ]
        if "is_storable" in Product._fields:
            domain.append(("is_storable", "=", True))
        else:
            domain.append(("type", "=", "consu"))
        products = Product.search(domain)
        templates = products.mapped("product_tmpl_id")
        supplier_ids = templates.mapped("seller_ids.partner_id").ids
        suppliers = request.env["res.partner"].sudo().browse(
            supplier_ids).exists().sorted("name")
        Department = request.env["vuma.department"].sudo()
        departments = Department.search([
            ("active", "=", True),
            "|", ("company_id", "=", False),
            ("company_id", "=", company.id),
        ], order="name")
        categories = request.env["product.category"].sudo().search(
            [], order="id", limit=500)
        lots = request.env["stock.lot"].sudo().with_company(company).search(
            [("company_id", "=", company.id)], order="name desc, id desc",
            limit=500)
        return _json({
            "ok": True,
            "suppliers": [{
                "id": supplier.id, "name": supplier.name,
            } for supplier in suppliers],
            "departments": [{
                "id": department.id, "name": department.name,
            } for department in departments],
            "categories": [{
                "id": category.id,
                "name": category.name,
                "complete_name": category.complete_name or category.name,
                "parent_id": category.parent_id.id or None,
            } for category in categories],
            "lots": [{
                "id": lot.id,
                "name": lot.name,
                "product_id": lot.product_id.id or None,
                "product": lot.product_id.display_name or "",
            } for lot in lots],
        })

    @http.route("/vuma/mobile/warehouse/stock/capture", type="http",
                auth="public", methods=["POST"], csrf=False)
    def warehouse_stock_capture(self, **kwargs):
        error = self._auth_error()
        if error:
            return error
        if not self._can("stocktake"):
            return self._deny("stocktake")
        payload = _payload()
        company = self._company()
        product = request.env["product.product"].sudo().with_company(
            company).browse(_int(payload.get("product_id"))).exists()
        if not product or not getattr(product, "is_storable", False):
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
        if location.company_id != company:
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
