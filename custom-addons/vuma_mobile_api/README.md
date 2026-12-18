# Vuma Mobile API

Odoo 20 add-on that serves the Vuma Retail Android app. It exposes a small,
session-authenticated JSON API for offline sync and for replaying quotations
that were created in the field without connectivity.

Dependencies: `base`, `web`, `sale_management`, `stock`, `account`,
`vuma_retail_ops`, `vuma_credit_hold`.

## Install

```bash
# copy (or symlink) into your addons path
cp -r custom-addons/vuma_mobile_api /path/to/odoo/addons/

# upgrade the database so the model and access rights are created
odoo -d vuma_retail -i vuma_mobile_api --stop-after-init
# later updates:
odoo -d vuma_retail -u vuma_mobile_api --stop-after-init
```

Or from *Apps → Update Apps List*, search "Vuma Mobile API" and install it.

No extra configuration is required. `web.base.url` (System Parameters) is
returned as `web_base` so the app can build absolute image and web-app URLs.

## Authentication

Routes are `auth='public'` with an explicit `_require_user()` check so that an
expired session gets a JSON `401` (with `auth_expired: true`) instead of an
HTML login redirect. Sign in through `/vuma/mobile/login`, which stores an Odoo
session cookie — keep using the same cookie jar for every later request.

Accounts using multi-factor authentication must sign in through the Odoo web
app first; the API answers `mfa_required: true`.

## Endpoints

All responses are JSON. Keys are `snake_case`.

The Android apps identify themselves with the `X-Vuma-App` header (`reps`,
`office`, `dispatch`, `receiving`, `picking`). Product pack rows always carry
pack sizes and selling prices; `landed_cost`, `gross_profit_percent`,
`markup_percent` and `markup_value` are included only for manager/owner/admin
accounts and are stripped whenever `X-Vuma-App: reps` is sent.

The web client of this install is branded to the `/vuma` path
(`/vuma/<path:subpath>` in `web/controllers/home.py`), while these API routes
live one level below it at `/vuma/mobile/*`. Odoo sees the full URL path, so a
base of `https://host` + `/vuma/mobile` is correct — do **not** add a second
`/vuma` prefix, that path belongs to the web client.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/vuma/mobile/health` | Liveness probe used for API-base discovery (`ok`, `api_version`). |
| POST | `/vuma/mobile/login` | `{db, login, password}` → session cookie, user, company, `web_base`. |
| POST | `/vuma/mobile/logout` | Ends the session. |
| GET | `/vuma/mobile/bootstrap` | User, permissions, companies, warehouses, price lists, row counts. |
| GET | `/vuma/mobile/products` | Paged products with variants, packs, price lines and stock. |
| GET | `/vuma/mobile/customers` | Paged customers with credit, price lists and related documents. |
| GET | `/vuma/mobile/orders` | Queued mobile quotations for this user (managers see all). |
| POST | `/vuma/mobile/orders` | Create a quotation idempotently from a client UUID. |
| GET | `/vuma/mobile/actions` | Recent field actions raised by this user (payment, credit note). |
| POST | `/vuma/mobile/actions` | Queue and replay one field action, or a batch of up to 50. |

### Paging

`products` and `customers` accept:

* `limit` (default 200, server maximum 500)
* `offset`
* `modified_since` — ISO timestamp for incremental refresh

Both return `paging: {offset, limit, returned, total, has_more, modified_since}`.

### Example: sign in and sync

```bash
BASE=https://102-68-97-93.sslip.io/vuma/mobile
JAR=$(mktemp)

curl -sS -c "$JAR" -X POST "$BASE/login" \
  -H 'Content-Type: application/json' \
  -d '{"db":"vuma_retail","login":"demo","password":"demo"}'

curl -sS -b "$JAR" "$BASE/bootstrap" | head -c 400
curl -sS -b "$JAR" "$BASE/products?limit=200" -o products.json
curl -sS -b "$JAR" "$BASE/customers?limit=200" -o customers.json
curl -sS -b "$JAR" "$BASE/orders"
```

### Example: queue a quotation

```bash
curl -sS -b "$JAR" -X POST "$BASE/orders" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_uuid": "8f5b1c2e-1f5a-4f5f-9d67-2f5f8f9a0001",
    "partner_id": 17,
    "company_id": 1,
    "price_list_id": 5,
    "note": "Deliver before 10:00",
    "lines": [
      {"product_id": 421, "pack_line_id": null, "quantity": 6},
      {"product_id": 430, "pack_line_id": 900, "quantity": 2}
    ]
  }'
```

Response:

```json
{"ok": true, "duplicate": false,
 "order": {"order_id": 128, "name": "S00042", "state": "draft",
           "amount_total": 431.7, "currency": "ZAR", "company_id": 1}}
```

Replaying the same `client_uuid` returns the original result with
`"duplicate": true` instead of creating a second quotation, which is what makes
the offline queue safe to retry.

Unit prices are **always** computed on the server from
`vuma.product.price.line` for the supplied `price_list_id`, `pack_line_id` and
quantity — the app only sends quantities. Credit holds
(`vuma_credit_hold`) and stock are also re-checked server-side.

### Example: record a payment / issue a credit note

`POST /vuma/mobile/actions` accepts either a single action at the top level or
`{"actions": [...]}` for a batch. Allowed `type` values are `collection`
(payment against invoices) and `credit` (credit note); anything else is
rejected with a readable error.

```bash
# Record a payment that was taken offline
curl -sS -b "$JAR" -X POST "$BASE/actions" \
  -H 'Content-Type: application/json' \
  -d '{
    "type": "collection",
    "client_uuid": "8f5b1c2e-1f5a-4f5f-9d67-2f5f8f9a0002",
    "payload": {
      "partner_id": 17,
      "invoice_ids": [4821],
      "amount": 100.0,
      "reference": "Field payment",
      "notes": "Cash at the door",
      "post": true
    }
  }'

# Issue a credit note; amount 0 (or omitted) credits the invoice in full
curl -sS -b "$JAR" -X POST "$BASE/actions" \
  -H 'Content-Type: application/json' \
  -d '{
    "type": "credit",
    "client_uuid": "8f5b1c2e-1f5a-4f5f-9d67-2f5f8f9a0003",
    "payload": {"invoice_id": 4821, "amount": 0, "reason": "Damaged goods"}
  }'
```

Response:

```json
{"ok": true, "results": [
  {"ok": true, "type": "collection", "client_uuid": "…",
   "state": "processed", "error": "",
   "result": {"receipt": "CR/26/0077", "receipt_id": 77,
              "state": "posted", "payment_id": 559}}
]}
```

Both actions run through `vuma.field.action`, the same idempotent queue the
browser field app uses, so replaying a `client_uuid` never posts a second
receipt or credit note. A previous **failed** attempt is retried with its
original payload; a completed one returns its original result with
`"state": "duplicate"`.

Server-side behaviour worth knowing:

* `post: true` posts the cash receipt immediately and allocates the payment to
  the supplied invoices. The journal must have an inbound payment method —
  otherwise the action fails with a clear configuration error and **no**
  receipt is left behind.
* A full credit note is a straight reversal of the invoice, then scaled so the
  credit equals exactly what the customer was invoiced (older invoices priced
  tax-excluded would otherwise be credited less under today's tax-included
  setting). `amount` on a partial credit note is the VAT-inclusive amount the
  customer sees.
* Every action is recorded in `vuma.field.action` with the acting user, so
  *Field Actions* in Odoo is the audit trail.

## Model

`vuma.mobile.order` stores: `client_uuid` (unique, the idempotency key),
`user_id`, `partner_id`, `company_id`, `payload`, `state`
(`received/processed/failed/duplicate`), `sale_order_id`, `result`, `error`,
`processed_date`. Menu: *Sales → Mobile Orders*, with a *Retry* action for
failed rows.

## Error format

```json
{"ok": false, "error": "This account may not create quotations."}
```

`401` responses include `"auth_expired": true`; `400`/`403`/`404` carry a
human-readable `error`. The Android client surfaces `error` directly in the UI.

## Verified

Exercised end-to-end against Odoo 20 on a clone of `vuma_retail`
(`health → login → bootstrap → products → customers → orders → POST orders`):

* unauthenticated `bootstrap`/`orders` → `401` with `auth_expired: true`;
* wrong password → `401` `Invalid username or password.`;
* `POST /orders` created draft quotation `TR/SO/00367` with server-side price
  and tax;
* replaying the same `client_uuid` returned `"duplicate": true` with the same
  `order_id` (no second quotation);
* a product owned by another company was rejected with a readable error and
  the row stored as `failed`.

The write actions were exercised on the same clone:

* `POST /actions` with `type: collection` posted cash receipt `CR/26/0077` and
  `CR/26/0078` and allocated real payments `559`/`560` to the invoices;
* a payment retried after a journal-configuration failure reprocessed the
  original payload and succeeded on the second attempt, leaving no orphan
  receipt;
* `type: credit` with `amount: 0` produced posted credit note
  `RTR/INV/2026/00003` for **368.00**, exactly the invoice total;
* a partial credit of `amount: 50` produced `RTR/INV/2026/00002` for **50.00**;
* replaying a processed `client_uuid` returned `"state": "duplicate"` with the
  original result — no second credit note;
* missing `client_uuid`, unsupported `type` and a blank reason each returned a
  readable `ok: false` error without creating a record;
* unauthenticated `POST /actions` → `401` with `auth_expired: true`;
* `GET /actions` listed this user's actions newest first.

The add-on is also installed in the local `vuma_retail` database, where
`/vuma/mobile/health` answers `200` from the already-running server (Odoo
picks the new registry up through registry signalling — no restart needed).

Odoo 20 specifics this add-on already accounts for: access rights go in
`security/ir.access.csv` using the `operation,domain` columns of `ir.access`;
system parameters are read with `get_str()` (not `get_param()`); and
`res.partner` has no `mobile` field, so that key is emitted as `""`.
