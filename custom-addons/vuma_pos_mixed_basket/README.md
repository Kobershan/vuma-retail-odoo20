# Vuma POS Mixed Basket

One till, one basket, one payment — goods from **Trade Rite** and **Siyaya DC**
scanned into the same POS basket, paid with a single tender, then split
server-side into **one sale and one invoice per company**, printed as **two till
slips** from one checkout.

Without this addon a basket can only belong to one company: the second
company's goods need a second till, a second queue and a second payment. With
it, checkout stays one transaction and the customer keeps moving.

## What happens on checkout

1. Every scanned line is checked against the stock of **both** companies and
   tagged with the company that actually holds it (company-less "shared"
   products belong to whichever company stocks them).
2. The customer sees **one total** and tenders **one amount**.
3. On payment the basket is split server-side into two `pos.order` records in
   the same session — one per company — each paid exactly in full (the till
   company keeps the change; other tenders are split proportionally).
4. Both parts are invoiced in the same pass, each on its **own company** with
   its own sale journal, and each settled from its own cash/bank tender.
5. **Two till slips** are printed (till company first, then the other), each
   showing its own goods plus the combined basket total and a cross-reference
   to its sibling slip.
6. The session closing screen and the cash drawer promise both companies'
   cash; the bank statement ends up holding only the till company's money.

If the till user is *not* a member of both companies, the checkout is refused
early with a message naming the company to add — nothing is posted half-way.

## Requirements

* Odoo 20 with `point_of_sale`, `pos_stock` and `vuma_multi_tenant`
  (installed automatically as dependencies).
* Both trading companies have their books set up: a sale journal, an income
  account, a receivable account and a cash journal each.
* A walk-in customer (`Point of Sale → Orders → Customers` → the public
  partner) exists on the till company.
* The cashier's user account is a member of **both** companies
  (*Settings → Users → Companies* on the user, or *Settings → Companies →
  Companies on my profile*).
* A receipt printer for the two slips (the normal POS web-fallback printing
  works too).

## Setup

1. **Create the till** on the till company (Trade Rite):
   *Point of Sale → Configuration → Point of Sale → New*. Give it a name and
   save.

2. **Enable the mixed basket**: open the till's *Settings* and switch on
   **Mixed Basket Till** (it sits right after the default-customer setting).
   Saving creates the other company's (Siyaya DC) cash payment method
   automatically, so a single basket can tender to both books.

3. **Stock**: put Trade Rite goods in the Trade Rite warehouse, Siyaya DC
   goods in the Siyaya DC warehouse. Products without a company (shared
   products) follow their stock — a shared product stocked only at Siyaya DC
   is sold as Siyaya DC stock.

4. **Cashiers**: make the till users members of both companies (see
   Requirements), then open the session from the POS app as usual.

Nothing else changes: single-company baskets print one slip and behave exactly
as before — only mixed baskets split.

## Testing

Unit tests (splits, invoices, payments, slips, closing, refusal):

```bash
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_dev \
    -u vuma_pos_mixed_basket --test-tags /vuma_pos_mixed_basket \
    --stop-after-init --max-cron-threads=0 --http-port=8070 \
    --logfile=/home/kob/.cache/vuma-pos-testlogs/vuma_pos_tests.log
```

End-to-end check against a real database (builds its own till, scans a mixed
basket, validates both invoices, prints both slips, closes the drawer —
everything rolls back):

```bash
./venv/bin/python odoo/odoo-bin shell -c odoo.conf -d vuma_dev --no-http \
    < ops_check_vuma_mixed_basket_pos.py
```

Both must end green (`0 failed` / `E2E PASSED`).

## Deploying to the live server

See `LIVE_SERVER.md` — copy the addon over SSH, run `-i` (first time) or `-u`
(updates) inside the `vuma-odoo` container, restart, and hard-refresh the
browsers so they pick up the new frontend bundle.
