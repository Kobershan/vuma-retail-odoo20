# Vuma Loyalty Connector

This addon is the **Vuma Retail side** of the integration with the separate
Vuma Loyalty multi-tenant service. Vuma Loyalty is not installed here, has no
tables in the Vuma Retail database and is not a Vuma Retail company.

The connector stores only:

* `vuma.loyalty.connection` — one record per external Vuma Loyalty store
  tenant: base URL, tenant API key, linked Vuma Retail company, last connection
  test result;
* `vuma.loyalty.outbox` — retry queue for earning and reversal calls when the
  external service cannot be reached.

Every balance, wallet, tier, member code, points ledger and subscription lives
in Vuma Loyalty.

## What the connector does

| Vuma Retail event | Vuma Loyalty API call |
|---|---|
| POS Vuma Loyalty button | `GET /api/v1/tenant`, `POST /api/v1/members/resolve`, `POST /api/v1/redemptions/quote` |
| POS paid order sync | `POST /api/v1/transactions/redeem` (if points used), `POST /api/v1/transactions/earn` |
| POS refund sync | `POST /api/v1/transactions/earn/reverse` |
| Website cart panel | `GET /api/v1/tenant`, `POST /api/v1/members/resolve` |
| Website cart apply/remove | `POST /api/v1/redemptions/quote` |
| Website order confirm | `POST /api/v1/transactions/redeem` (if points used), `POST /api/v1/transactions/earn` |
| Account invoice posted | `POST /api/v1/transactions/earn` (channel `account`) |
| Vendor credit note posted | `POST /api/v1/transactions/earn/reverse` |
| Cancelled sale order | `POST /api/v1/transactions/redeem/return` and `POST /api/v1/transactions/earn/reverse` |

Earning and reversal calls made after a sale is already valid go through
`vuma.loyalty.connection._vuma_send_or_queue`. If the external service cannot
be reached, the event is queued in the outbox and retried by a 5-minute cron
(with exponential backoff, up to 10 attempts). Business refusals (not enrolled,
channel not in plan, member limit, value mismatch) are logged and not retried.
Redemptions are always synchronous: the customer is receiving value now, so if
Vuma Loyalty cannot validate the wallet, the redemption line is refused.

## Configuration

1. Install the addon:

   ```bash
   ./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
       -i vuma_loyalty_connector --stop-after-init --no-http --workers=0
   ```

2. In the separate Vuma Loyalty service, create one store tenant per shop
   (each store is its own tenant) and copy its API key.
3. In Vuma Retail open **Vuma Loyalty Connector → Store Tenant Connections**
   and create a connection for each shop:
   * **Name** — the store/tenant name, e.g. Trade Rite;
   * **Vuma Retail Company** — the Odoo company that owns those sales;
   * **Vuma Loyalty Base URL** — e.g. `http://127.0.0.1:8075` or the HTTPS
     public URL of the standalone service (no `/api/v1` suffix);
   * **Tenant API Key** — the `vl_live_...` key from that tenant.
4. Use **Test Connection**; it calls `/api/v1/tenant` and shows the remote
   tenant, plan, subscription state and allowed channels.
5. Link a specific tenant where needed:
   * **Point of Sale → Configuration → Point of Sale → Vuma Loyalty Store Tenant**
   * **Website → Configuration → Websites → Vuma Loyalty Store Tenant**
   * Empty means "use the company's first active connection".
6. Ensure at least one internal user has the **Vuma Loyalty Connector Manager**
   group (it implies Settings/System) to manage keys.

## Requirements

* `point_of_sale`, `website_sale`, `sale_management`, `account` — installed as
  dependencies.
* Network access from the Odoo server to the Vuma Loyalty base URL.
* The `requests` Python package (already present in the Odoo environment).

## Points rules at the Vuma Retail edge

* **POS** — the cashier taps **… → Vuma Loyalty**, sees the wallet for that
  till's store tenant, picks a number of points, and the connector adds the
  negative **Vuma Loyalty Redemption** service line. On sync the connector asks
  Vuma Loyalty to redeem synchronously (with the expected rand value), then
  queues/sends earning on the net goods value.
* **Ecommerce** — a logged-in customer sees the Vuma Loyalty panel under the
  cart total. Applying points calls the remote quote and adds a negative order
  line. On confirmation the connector redeems the points and earns on the net
  goods value. The website order's invoice does **not** earn a second time.
* **Account sales** — posting a customer invoice sends earning for the
  VAT-exclusive goods value after any loyalty discount. Credit notes send a
  pro-rata reversal against the original earning source.
* **Store isolation** — the tenant API key in the connection defines the store.
  A member's points at another store tenant are never available through this
  connection; Vuma Loyalty returns `insufficient_points` with the balance at
  this store.

## Product and data

The addon creates the technical service product **Vuma Loyalty Redemption**
(`vuma_loyalty_connector.product_vuma_loyalty_redemption`), flagged
`vuma_loyalty_redemption_product`. POS loads it but hides it from the product
grid. Redemption lines cannot exist without the flag and a positive points
count.

No loyalty data is stored locally beyond integration bookkeeping: order/invoice
fields for points sent or redeemed, connection records and outbox events.
