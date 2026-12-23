# Vuma Pulse Connector — Setup Guide

Vuma Pulse is a **separate multistore customer ordering application** that works
with Vuma Retail. Supplier companies that run Vuma Retail (for example Trade
Rite and Siyaya DC) subscribe to Vuma Pulse as tenants. Their customers install
that supplier's shop as an app on a phone, tablet or computer and order **Cash
on Delivery** or **On Account**, at **customer-specific prices** with **live
stock** from Vuma Retail. Orders are pulled into Vuma Retail as sales orders.

- Vuma Pulse service: `/home/kob/Documents/vuma-pulse` (see its `README.md`)
- Local Vuma Pulse service: `http://127.0.0.1:8076`
- Vuma Retail addon: `custom-addons/vuma_pulse_connector`

## 1. Start Vuma Pulse

```bash
cd /home/kob/Documents/vuma-pulse
./scripts/run_service.sh            # or: python3 -m vuma_pulse run
```

If the service/database is new, seed plans, admin and demo supplier tenants:

```bash
python3 -m vuma_pulse init-demo     # prints API keys, writes data/demo_credentials.txt
```

This creates two separate tenants:

| Tenant | Portal login | Shop URL | Plan |
|---|---|---|---|
| Trade Rite | `stores+tradrite@vumapulse.co.za` / `StoreDemo!2026` | `/shop/trade-rite/` | Growth |
| Siyaya DC | `stores+siyaya@vumapulse.co.za` / `StoreDemo!2026` | `/shop/siyaya-dc/` | Enterprise |

Platform admin: `http://127.0.0.1:8076/admin/login` ·
`admin@vumapulse.co.za` / `VumaPulse!2026`.

Each tenant has its own API key (`vp_live_...`), shown once on creation and
stored in `data/demo_credentials.txt` for the local demo.

## 2. Install the addon in Vuma Retail

```bash
cd /home/kob/Documents/vuma-retail
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
    -i vuma_pulse_connector --stop-after-init --no-http --workers=0
```

Restart the running Odoo process afterwards so the web client loads the new
views. The addon installs **Vuma Pulse Connector → Connections**, a **Vuma
Pulse** tab on customers, Vuma Pulse fields on sales orders, the customer login
wizard and a 5-minute scheduled action.

## 3. Connect a company

Open **Vuma Pulse Connector → Connections → New** (or Sales → Vuma Pulse
Connections):

| Field | Example |
|---|---|
| Supplier / Tenant Name | `Trade Rite` |
| Vuma Retail Company | `Trade Rite` |
| Vuma Pulse Base URL | `http://127.0.0.1:8076` |
| Tenant API Key | Trade Rite's `vp_live_...` from `data/demo_credentials.txt` |
| Public Vuma Retail URL | optional, e.g. `https://vuma.example.com` (product images) |
| Stores to Publish | optional; empty publishes all company warehouses |
| COD Payment Term | optional; applied to imported Cash on Delivery orders |

Click **Test Connection**. It should show the remote tenant, plan,
subscription state and the customer shop URL (`.../shop/trade-rite/login`).

Do the same on another connection for **Siyaya DC** with Siyaya's company and
API key — it is a separate Pulse tenant with its own stores, catalogue, price
lists, customers and orders.

## 4. Set customer pricing and payment mode

Customer-specific shop prices come from the **customer's price list in Vuma
Retail**, for the trading company:

1. On the customer (`res.partner`), open the **Sales & Purchase** tab and set
   **Pricelist** (e.g. *Trade Rite - Trade Prices* = 15% off for one customer,
   *Trade Rite - Wholesale Prices* = 10% off for another). Two customers of the
   same supplier therefore see different prices in the shop.
2. Open the **Vuma Pulse** tab:
   - tick **Vuma Pulse Customer**;
   - choose **Vuma Pulse Payment Mode**: *On Account* or *Cash on Delivery*.
3. Click **Sync Catalogue & Customers** on the connection (or wait for cron).

What gets published:

- **Products**: active, sellable variants of the company (and shared products
  with no company), excluding the Vuma Loyalty redemption service product.
  Prices are the product's Sales Price; VAT % and the tax's `price_include`
  setting are sent so the shop shows VAT the same way as Vuma (Vuma's 15% tax
  is price-included, so prices are shown **incl. VAT** and VAT is backed out of
  the order total).
- **Price lists**: active company and global price lists. Fixed and percentage
  lists are sent as rules; formula/markup/cost-based lists are resolved by Odoo
  to final per-variant prices.
- **Stock**: each variant's free quantity in each published warehouse. Products
  that are not stock-tracked are orderable without a stock limit.
- **Customers**: customers with **Vuma Pulse Customer** ticked, with email,
  phone, address, payment mode, price list id, credit limit, credit
  exposure/outstanding balance and credit hold (Vuma's group values when those
  fields exist, otherwise `credit_limit` and posted receivable balance).
  Unticking the box or archiving the customer deactivates them in Pulse on the
  next sync.
- **Stores**: the company's warehouses become selectable stores in the shop.

## 5. Create customer shop logins

Customers never self-register. The supplier creates the username and password:

- **Vuma Retail**: open the customer → **Vuma Pulse** tab → **Create / Reset
  Shop Login** (manager group required). Enter username (defaults to email) and
  password twice. The password is sent once to Pulse and never stored in Odoo.
- **Vuma Pulse supplier portal**: `http://127.0.0.1:8076/portal/login` →
  **Customers** → open a customer → **Shop login** → create/reset password (or
  remove the login). The portal also lets the supplier override the customer's
  payment mode or switch online ordering off for that customer.

Share the shop URL (`.../shop/<slug>/`) and login. The customer can install the
shop as an app from the browser (Android/Chrome prompt, iOS Add to Home Screen,
desktop address-bar install icon) at no charge.

## 6. Customer ordering and order flow

1. Customer signs in at the supplier's shop, sees their customer-specific
   prices and per-store stock, builds a cart and checks out.
2. Payment is the customer's configured mode:
   - **Cash on Delivery** — allowed when COD is enabled on the plan/tenant.
   - **On Account** — allowed when on-account is enabled on the plan/tenant;
     refused if the customer is on credit hold or the order total would exceed
     available credit (credit limit minus exposure/outstanding).
3. The order is stored as **Waiting for supplier** and its quantity reduces the
   displayed stock immediately so another customer cannot buy the same last
   unit before the ERP sync.
4. The connector's **Pull Orders Now** / 5-minute cron pulls it and creates a
   **confirmed sales order** in the company:
   - customer = the synced partner; store = the selected warehouse;
   - price list = the customer's assigned price list;
   - line prices re-checked against Odoo's price list (rejected if changed);
   - stock in the warehouse checked for storable products;
   - credit hold / credit limit checked for on-account orders;
   - `origin` and `client_order_ref` = the Pulse order number;
   - payment, fulfilment, delivery address and customer note added to the order
     note; Vuma's own order checks and `action_confirm()` still run.
5. On success the order is acknowledged as imported with the Vuma Retail sales
   order number (e.g. `TR/SO/00374`); the customer sees it on the order page.
   If Vuma Retail refuses it, the draft is rolled back and the customer sees
   the exact reason (for example credit limit exceeded, out of stock, price
   changed).
6. Status updates (`confirmed`, `delivered`, `invoiced`, `cancelled`) are
   pushed back on the next cron run and appear on the customer's timeline.

## 7. Cron and manual buttons

| Button | Action |
|---|---|
| **Test Connection** | `GET /api/v1/tenant`; updates remote status |
| **Sync Catalogue & Customers** | Pushes stores, price lists, products + stock, customers, sends heartbeat |
| **Pull Orders Now** | Pulls pending orders into sales orders, acknowledges each, then pushes order statuses |
| **Open Customer Shop** | Opens the shop login URL in a new browser tab |

Scheduled action: **Vuma Pulse Connector: sync catalogue, pull orders and push
statuses**, every 5 minutes, for connections with **Automatic Sync** on.
Sync runs heartbeat → catalogue → customers; errors are stored in **Last Error**
and sent in the heartbeat so the Pulse supplier dashboard shows the problem.
Sync refuses (and stores the message) when the Pulse subscription is suspended,
past due or cancelled.

## 8. Supplier subscription billing (Pulse)

Supplier companies pay Vuma Pulse a monthly or annual subscription
(Starter R399, Growth R899, Enterprise R1,999 per month — see the Pulse
`README.md` for the seeded plans). In the Pulse platform admin or supplier
portal:

- admin: **Suppliers → open supplier → Start subscription & bill / Bill next
  period / Suspend / Activate**; mark invoices paid on the invoice page;
- daily jobs run automatically in the service (or `python3 -m vuma_pulse cron`);
- the supplier portal shows the plan, invoices and current subscription state.

## 9. Verified local end-to-end

The following was verified against the local live Vuma Retail database (`vuma_retail`)
and the local Pulse service (`127.0.0.1:8076`):

- `vuma_pulse_connector` installed cleanly; connection test to Trade Rite went
  to "Connected on the Growth plan (trial)".
- Trade Rite sync produced 1 store, 39 products, 4 price lists and enabled
  customers; price lists synced as percentage rules (15% Trade, 10% Wholesale,
  fixed Retail).
- Customer 2914 (Sunrise, 15% price list) saw Portland Cement at **ZAR 180.84
  incl. VAT**; customer 2917 (City Centre, 10% price list) saw it at **ZAR
  191.48 incl. VAT**.
- Sunrise placed an on-account order for 3 × cement: Pulse subtotal ZAR 471.76,
  VAT ZAR 70.76, total ZAR 542.52. Vuma Retail created confirmed sales order
  `TR/SO/00372` for partner 2914, pricelist 280, warehouse Trade Rite
  Warehouse, lines at 180.84, amounts 471.76 / 70.76 / 542.52 — exact match.
- City Centre placed a COD order for 2 × cement: Pulse and Vuma Retail both
  ZAR 333.01 + VAT 49.95 = **ZAR 382.96**; imported as confirmed `TR/SO/00374`
  with COD payment mode and pushed status `confirmed` back to Pulse.
- Harbour Fresh Foods' COD order was **rejected** with the reason "Order
  TR/SO/00373 is blocked by the order check. Resolve the credit issue or get
  an owner override." because its 500 credit limit was already exposed by an
  earlier open order; the customer sees the rejection reason in the shop.
- The Vuma Pulse login wizard created a new shop username/password and the
  customer immediately signed in with it.
- Siyaya DC synced as a separate Pulse tenant (its own warehouse 602, its own
  price lists and customers), leaving Trade Rite's shop untouched.

Note: the local dev database also contains earlier test orders from the first
end-to-end run (before the VAT-inclusive/total-alignment fix); they are test
artifacts and their Pulse orders show the old totals. New orders are exact.

Also fixed while testing: `vuma_loyalty_connector` called `partner.mobile`,
which does not exist on Odoo 20's `res.partner`, and crashed every sales order
confirmation through the loyalty customer helper. It now reads `mobile` only if
the field exists, so Pulse orders (and ordinary sales orders) can confirm.

## 10. Troubleshooting

| Symptom | Check |
|---|---|
| "Could not reach the Vuma Pulse service" | Pulse is running at the Base URL; firewall/TLS; no `/api/v1` suffix needed |
| "Vuma Pulse: The Growth plan is limited to ..." | Plan limits (stores/customers/products); archive items or upgrade plan |
| "Vuma Pulse: ... subscription is Suspended/Past Due" | Pulse supplier subscription; pay/raise invoice and resume |
| Orders stay "Waiting for supplier" | Connection **Automatic Sync** on; cron running; **Last Error**; pull orders manually |
| Order rejected "price changed" | Customer price list changed between sync and order; resync catalogue and let customer reorder |
| Order rejected by Vuma order check | Credit limit/group exposure, credit hold, duplicate or stock; resolve in Vuma Retail |
| Customer cannot sign in | Login exists in Pulse (portal customer page), correct shop slug, password reset from portal or wizard |
| Prices differ from ERP | Resync; check customer's pricelist for the trading company; check tax `price_include` setting |
| Product images missing | Set **Public Vuma Retail URL** so the shop can load `/web/image/...` |

## 11. Files

- `custom-addons/vuma_pulse_connector/README.md` — addon details
- `custom-addons/vuma_pulse_connector/models/connection.py` — API client, sync,
  order import, status push, cron
- `custom-addons/vuma_pulse_connector/models/res_partner.py` —
  `vuma_pulse_enabled`, `vuma_pulse_payment_mode`, login wizard launcher
- `custom-addons/vuma_pulse_connector/models/sale_order.py` — order trace fields
- `custom-addons/vuma_pulse_connector/wizard/pulse_credentials.py` — login wizard
- `/home/kob/Documents/vuma-pulse/README.md` — pulse service docs, API and tests
