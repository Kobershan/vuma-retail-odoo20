# Vuma Pulse Connector

This addon is the **Vuma Retail side** of the integration with the separate
Vuma Pulse multistore ordering service. Vuma Pulse is not installed here, has
no tables in the Vuma Retail database and is not a Vuma Retail company.

The connector stores only:

* `vuma.pulse.connection` — one record per Vuma Pulse supplier tenant: base
  URL, tenant API key, linked Vuma Retail company, optional public Vuma URL for
  product images, stores (warehouses) to publish and an optional COD payment
  term;
* `res.partner` fields — `Vuma Pulse Customer` (sync opt-in), `Vuma Pulse
  Payment Mode` (`On Account` / `Cash on Delivery`) and `Vuma Pulse Last
  Synced`;
* `sale.order` fields — `Vuma Pulse Order ID`, `Vuma Pulse Payment` and
  `Vuma Pulse Last Status Pushed` (for status sync and idempotency).

Every store, product, price list, stock quantity, customer, order and
subscription lives in Vuma Pulse. Vuma Retail remains the supplier's system of
record.

## What the connector does

| Direction | Action | Vuma Pulse API |
|---|---|---|
| Vuma Retail → Pulse | Test connection, show remote tenant/plan/shop URL | `GET /api/v1/tenant` |
| Vuma Retail → Pulse | Push warehouses (stores) | `POST /api/v1/sync/catalog` |
| Vuma Retail → Pulse | Push price lists (fixed + % rules; formula/cost rules resolved to fixed variant prices) | `POST /api/v1/sync/catalog` |
| Vuma Retail → Pulse | Push sellable products with price, VAT %/included flag and per-warehouse free stock | `POST /api/v1/sync/catalog` |
| Vuma Retail → Pulse | Push opted-in customers with payment mode, price list, credit limit, exposure/outstanding, credit hold and address | `POST /api/v1/sync/customers` |
| Vuma Retail → Pulse | Create or reset a customer's shop username and password (wizard) | `POST /api/v1/customers/credentials` |
| Vuma Retail → Pulse | Connector check-in / sync error | `POST /api/v1/heartbeat` |
| Pulse → Vuma Retail | Pull pending customer orders | `GET /api/v1/orders/pending` |
| Vuma Retail → Pulse | Acknowledge order imported as a sale order, or rejected with a reason | `POST /api/v1/orders/{id}/ack` |
| Vuma Retail → Pulse | Push later sales order status (confirmed, delivered, invoiced, cancelled) | `POST /api/v1/orders/status` |

## Order import behaviour

For each pending Pulse order, `poll_orders()` runs in its own savepoint:

1. If a sales order with this `vuma_pulse_order_id` already exists in the
   company, reuse it (idempotent retry if a previous acknowledgement failed).
2. Validate the customer (`external_customer_id` is the Vuma Retail partner
   id), store (`store_external_id` is the warehouse id), products, quantities
   and stock (free quantity in the selected warehouse for storable products).
3. Refuse customers on credit hold and on-account orders over available credit
   (Vuma's own group credit limit / exposure when those fields exist, otherwise
   the customer's credit limit and posted receivable balance).
4. Check that the customer's assigned price list still produces the price the
   customer agreed to in Pulse (tolerance 0.01); the line is created with that
   price so Pulse and Vuma Retail totals match to the cent.
5. Create a sales order against the customer's price list and the selected
   warehouse, set `origin`/`client_order_ref` to the Pulse order number, add
   the payment/fulfilment/delivery/note details and confirm it. Vuma's own
   order checks (credit, duplicate, margin, stock) still run on confirm.
6. If the order is refused (including any Vuma Retail order-check block or
   price change), the draft order is rolled back and Pulse is acknowledged
   `rejected` with the reason, which the customer sees on their order timeline.
7. Otherwise Pulse is acknowledged `imported` with the Vuma Retail sales order
   number (e.g. `TR/SO/00374`).

`push_order_statuses()` maps sales order state to Pulse: confirmed when the
sale order is confirmed, delivered when all pickings are done, invoiced when a
posted customer invoice exists, cancelled when cancelled. Only changed
statuses are sent.

## Stores, price lists, VAT and customers

* **Stores** are the company's warehouses. Leave *Stores to Publish* empty to
  publish all company warehouses, or pick specific warehouses.
* **Price lists** published are active price lists owned by the company plus
  global price lists. Odoo 20 percentage price lists (`compute_price =
  discount`, base `list_price`) are sent as percentage rules; fixed price lists
  are sent as fixed rules with the same variant/product/category/global scope
  and minimum quantities. Any list using markup/formula, cost bases or another
  price list is resolved with Odoo's own `_get_product_price` into fixed
  per-variant prices, so the shop price always matches Odoo.
* **VAT** — Vuma's sales tax is price-included (`price_include = True`). The
  connector sends `tax_percent` and `tax_included`; Pulse displays prices
  **incl. VAT** for those products and backs VAT out of the order total. The
  connector sends tax-exclusive and tax-inclusive products correctly by
  inspecting the product's sale taxes.
* **Customers** are synced only when **Vuma Pulse Customer** is ticked on the
  partner. Unticking (or archiving the partner) sends `active = 0` on the next
  sync. Payment mode is set per customer with **Vuma Pulse Payment Mode**.
  Credit values use Vuma's group credit limit and group exposure when those
  fields are installed, otherwise `credit_limit` and the posted receivable
  balance.
* **Shop logins** are never stored in Vuma Retail. The **Create / Reset Shop
  Login** button on the partner's *Vuma Pulse* tab opens a wizard that sends
  the username/password once to Pulse. The supplier can also create/reset
  logins directly in the Pulse supplier portal.
* **Stock** is each variant's `free_qty` in each published warehouse (Odoo
  rounds to the product unit); non-storable products are sent as untracked and
  can be ordered without a stock limit.

## Configuration

1. Install the addon (restart Odoo after installing):

   ```bash
   ./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
       -i vuma_pulse_connector --stop-after-init --no-http --workers=0
   ```

2. In the separate Vuma Pulse service create one supplier tenant per company
   (or use `init-demo` for Trade Rite and Siyaya DC) and copy its API key.
3. In Vuma Retail open **Vuma Pulse Connector → Connections** and create a
   connection:
   * **Supplier / Tenant Name** — e.g. Trade Rite;
   * **Vuma Retail Company** — the Odoo company that owns the sales;
   * **Vuma Pulse Base URL** — e.g. `http://127.0.0.1:8076` or the HTTPS URL
     (no `/api/v1` suffix);
   * **Tenant API Key** — the `vp_live_...` key from that tenant;
   * optional **Public Vuma Retail URL** — used for product image URLs;
   * optional **Stores to Publish** and **COD Payment Term**.
4. Click **Test Connection**; it shows the remote tenant, plan, subscription
   state and the customer shop URL.
5. On customers, open the **Vuma Pulse** tab, tick **Vuma Pulse Customer**,
   choose the payment mode and make sure the customer has the correct
   **Pricelist** for the trading company.
6. Click **Sync Catalogue & Customers** (or wait for the 5-minute cron).
7. Click **Create / Reset Shop Login** for a customer, or use the Pulse supplier
   portal to create logins for your customers.
8. New orders are pulled by **Pull Orders Now** or the 5-minute cron; the
   customer sees updates as the sales order progresses.

A Vuma Pulse manager group (`Vuma Pulse Connector Manager`, implies Settings)
is required to manage connections, API keys and the customer login wizard.
Sales users can read connections.

## Scheduled job

`Vuma Pulse Connector: sync catalogue, pull orders and push statuses` runs
every 5 minutes for connections with **Automatic Sync** enabled. Each step runs
in its own savepoint so a catalogue failure does not roll back imported orders
or acknowledgement calls; each order import also has its own savepoint.

## Requirements

* `base`, `mail`, `sale_management`, `stock`, `account` (installed as
  dependencies).
* Network access from the Odoo server to the Vuma Pulse base URL.
* The `requests` Python package (already used by the Vuma Loyalty connector).

See `VUMA_PULSE_CONNECTOR_SETUP.md` at the repository root for the full setup,
demo flow and verification notes.
