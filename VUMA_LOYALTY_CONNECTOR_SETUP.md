# Vuma Loyalty Connector — Setup

Vuma Loyalty is a **separate multi-tenant business and standalone service** at
`/home/kob/Documents/vuma-loyalty`. It is not part of this Vuma Retail app or
database.

Vuma Retail talks to it through `custom-addons/vuma_loyalty_connector`, which
holds only the service base URL and one tenant API key per store. See
`custom-addons/vuma_loyalty_connector/README.md` for the technical details and
`/home/kob/Documents/vuma-loyalty/README.md` for the Vuma Loyalty platform.

## Local services

| Service | URL | Location |
|---|---|---|
| Vuma Loyalty (standalone, multi-tenant) | `http://127.0.0.1:8075` | `/home/kob/Documents/vuma-loyalty` |
| Vuma Retail (Odoo + connector) | `http://127.0.0.1:8069` | `/home/kob/Documents/vuma-retail` |

Start/stop the standalone service:

```bash
cd /home/kob/Documents/vuma-loyalty
./scripts/run_service.sh
./scripts/stop_service.sh
```

## Store tenants that are already connected

On the local database the connector is installed and configured with:

| Vuma Retail company | Vuma Loyalty tenant | Tenant portal login |
|---|---|---|
| Trade Rite | Trade Rite (`trade-rite`) | `stores+tradrite@vumaloyalty.co.za` / `StoreDemo!2026` |
| Siyaya DC | Siyaya DC (`siyaya-dc`) | `stores+siyaya@vumaloyalty.co.za` / `StoreDemo!2026` |

Each tenant has its own API key. The keys are stored in the connection records
and are shown only when a key is created or rotated. The Vuma Retail website is
linked to the Trade Rite tenant; any till without an explicit tenant falls back
to its company's first active connection.

Platform admin for Vuma Loyalty: `http://127.0.0.1:8075/admin/login`
(`admin@vumaloyalty.co.za` / `VumaLoyalty!2026` locally).

## Adding or changing a store

1. In Vuma Loyalty (platform admin), open **Stores → + New store tenant**:
   * name, legal name, contact email and portal password;
   * plan (Starter / Growth / Enterprise), billing cycle, trial days, optional
     agreed price override;
   * channel switches and reward rules (points per R1, point value, minimum
     redemption points, maximum redemption %, expiry, auto-enrol).
2. Copy the API key shown once after creation.
3. In Vuma Retail open **Vuma Loyalty Connector → Store Tenant Connections →
   New**:
   * name the store, choose the Vuma Retail company;
   * base URL `http://127.0.0.1:8075` (or the production HTTPS URL);
   * paste the tenant API key;
   * save and click **Test Connection**.
4. Optionally point a specific website or till at that connection
   (**Website → Vuma Loyalty Store Tenant**, **Point of Sale → Vuma Loyalty
   Store Tenant**).

## Channels in Vuma Retail

### In store (POS)

1. The till needs a **Vuma Loyalty Store Tenant** connection.
2. At the product screen tap **…** (more actions) → **Vuma Loyalty**.
3. Select the customer; the dialog shows the member's tier, points available at
   **this store** and the maximum usable on the basket.
4. Enter points and apply; a negative **Vuma Loyalty Redemption** line is added.
5. On payment sync the connector redeems synchronously in Vuma Loyalty, then
   sends earning on the net goods value. If Vuma Loyalty is unreachable the
   redemption is refused; earning is queued in **Queued Events** for retry.

### Ecommerce

A logged-in customer sees **Vuma Loyalty** under the cart total on `/shop/cart`.
Apply/remove points there. Points are redeemed on order confirmation; earning
on the net paid goods value is sent then and the later invoice does not earn a
second time.

### Account sales

Posting a customer invoice sends earning on the invoice's net goods value after
any loyalty discount. Credit notes send a pro-rata reversal against the
original earning source. A credit note against a website order reverses the
earning recorded at order confirmation. Account orders can use **Redeem Points**
in the Vuma Loyalty group on the sale order form.

## Refunds, cancellations and outages

* A POS refund sends a pro-rata clawback against the refunded lines.
* A cancelled sale order returns redeemed points and reverses points earned on
  confirmation.
* Earning and reversal calls that cannot reach Vuma Loyalty are written to
  **Queued Events** and retried by the 5-minute cron (with exponential backoff,
  up to 10 attempts). Each event shows attempts, last error, next attempt and
  can be retried manually. Redemptions are never queued.
* Business refusals from Vuma Loyalty (channel not in plan, not enrolled,
  member limit, value mismatch) are logged and not queued because retrying the
  same event would not fix them.

## Subscription billing in Vuma Loyalty

Plans, store subscriptions and invoices are managed only in Vuma Loyalty:

* **Start subscription & bill** raises the first invoice and activates the
  store; **Bill next period** raises the next one.
* **Mark as paid** records payment on an invoice; **Void** cancels an unpaid
  one.
* Daily jobs invoice ended trials/renewals, suspend non-renewing stores, move
  stores with invoices overdue beyond the grace period to **Past Due**, expire
  inactive wallets and credit birthday bonuses.
* A store that is Past Due, Suspended or Cancelled gets no earning or
  redemption; Vuma Retail receives `channel_not_allowed` and does not block
  ordinary sales (only an attempted redemption fails).

## Verification performed

* Vuma Loyalty standalone: 13 pytest tests pass (service logic + live HTTP API,
  admin portal, tenant portal and member portal).
* Vuma Retail connector installed on the local database; both store connections
  return `Trade Rite · Growth plan · trial · channels: pos, ecommerce, account`
  and the equivalent for Siyaya DC from the live service.
* End-to-end against the live Vuma Loyalty service (on a rolled-back test copy
  of Vuma Retail):
  * account invoice R100 → 100 points earned in the Trade Rite tenant;
  * website cart R100, 50 points applied (R5 off) → order confirmed with 95
    points earned → wallet 145;
  * website invoice posted → wallet still 145 (no double count);
  * credit note posted → 100 points reversed → wallet 45;
  * POS lookup returned the Trade Rite member with 45 points and R4.50 maximum
    value; trying to quote 50 points was refused with
    "Only 45.00 Vuma Loyalty points are available at Trade Rite. Points earned
    at other stores cannot be used here."
* POS frontend asset bundle compiles with the connector button and template.
