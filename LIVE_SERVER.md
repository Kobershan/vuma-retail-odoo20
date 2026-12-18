# Live Server

**When I say "LIVE SERVER", this is the address:**

```
https://102-68-97-93.sslip.io/vuma/
```

- Public IP: `102.68.97.93` (the `102-68-97-93.sslip.io` name just resolves to it)
- Odoo 20 is served behind Caddy under the **`/vuma/` path prefix**
- Code lives at **`/root/vuma-deploy`** (a plain directory, not a git clone)
  and Odoo runs in Docker Compose: containers **`vuma-odoo`** and **`vuma-db`**
- Deploy steps are in the *Code deploy* section below (older notes mentioning
  `/srv/vuma/app` and a systemd `odoo.service` describe a layout this host
  never used)

Everything tested against "the live server" means **this host**, not the
local machine served through a Cloudflare tunnel.

## Access

### HTTP / Odoo login

The Odoo web client opens at `/vuma/`, but the JSON-RPC endpoints live at the
**root** path (`/web/...`). Calls to `/vuma/web/...` fail with
"Session expired (invalid CSRF token)" — use `/web/...` instead.

The deployment admin login is the one printed by `deploy/bundle/start.sh`
(local, gitignored). It works against this server.

### SSH

Login as **`root`** with password auth (the password is in the gitignored
`.sshrootpass` file at the repo root). The local `~/.ssh/id_ed25519` key is
**not** authorised for `kob@`, so use root:

```bash
export SSHPASS="$(cat .sshrootpass)"
sshpass -e ssh -o StrictHostKeyChecking=no \
    -o PreferredAuthentications=password -o PubkeyAuthentication=no \
    root@102.68.97.93 'hostname; docker ps'
```

**Code deploy** — the server directory is *not* a git clone, so files are
copied over SSH, then the module is upgraded inside the container:

```bash
export SSHPASS="$(cat .sshrootpass)"

# 1. copy the changed addon(s)
tar czf - --exclude='__pycache__' --exclude='*.pyc' \
    -C custom-addons vuma_picking_slip \
  | sshpass -e ssh -o StrictHostKeyChecking=no \
      -o PreferredAuthentications=password -o PubkeyAuthentication=no \
      root@102.68.97.93 'tar xzf - -C /root/vuma-deploy/custom-addons/'

# 2. upgrade the module (and restart)
sshpass -e ssh -o StrictHostKeyChecking=no \
    -o PreferredAuthentications=password -o PubkeyAuthentication=no \
    root@102.68.97.93 \
    'cd /root/vuma-deploy && docker compose --env-file deploy/bundle/.env \
        exec -T odoo odoo -c /var/lib/odoo/odoo.conf -d vuma_retail \
        -u vuma_picking_slip --stop-after-init --workers=0'

sshpass -e ssh -o StrictHostKeyChecking=no \
    -o PreferredAuthentications=password -o PubkeyAuthentication=no \
    root@102.68.97.93 \
    'cd /root/vuma-deploy && docker compose --env-file deploy/bundle/.env \
        restart odoo'
```

Verify afterwards: container `vuma-odoo` healthy, `https://102-68-97-93.sslip.io/vuma/`
returns 200, and `ir.module.module` shows the new version for the addon.

Live code state (2026-12-18): `vuma_retail_ops` **2.4.0** deployed with the
pack-size Retail Price Calculator table (landed cost, gross profit %, markup %,
markup value, new selling prices excluding/including VAT, VAT %, current
selling price and activate), migration `2.4.0` filled pricing on the 10
existing pack rows; `vuma_mobile_api` **1.1.0** serves the pack pricing table
and strips cost/markup from the field-rep app (`X-Vuma-App: reps`, plus any
non-manager account); `cognify_admin_shell` **1.3.8**; `vuma_multi_tenant`
**2.2.3**; `customer_engagement`, `vuma_import_middleware`,
`vuma_sars_returns`, `vuma_store_dashboard` and `vuma_warehouse_ops` are
installed. Earlier: `vuma_picking_slip` **1.7.0** deployed 2026-11-02;
`vuma_pos_mixed_basket` **1.0.0** deployed 2026-11-05; `vuma_pos_policy`
**1.0.0** (20.0.1.0.0) deployed 2026-11-08 — see below. Database backup before
the 2026-12-18 upgrade is `/root/vuma-backup-before-pack-pricing-20261218-144458.dump`.

## POS discount policy (deployed 2026-11-08)

`vuma_pos_policy` makes the till a **no-manual-discount** POS:

* line discounts and global discounts are forced **off** on every
  `pos.config` (existing and new); trying to switch them back on in Settings
  raises a clear error;
* **Price Control** is forced **on**, so only POS managers can change a
  product price at the till (a manager price override is the authorised
  "special");
* a server-side constraint rejects any `pos.order.line.discount` that is not
  a configured special (loyalty reward line, global-discount product line, a
  line paying an existing sale order, or a refund) — an old cached till, an
  offline client or an RPC call cannot smuggle a discount through;
* the discount **barcode** action is also blocked in the POS UI;
* configured specials keep working: pricelist rules change the POS price
  (no `discount` field involved), loyalty/promotion rewards are recognised;
* the back-office product/customer caps from `vuma_retail_ops` are **not**
  applied at the till — the module deliberately has no dependency on
  `vuma_retail_ops`, so account-specific arrangements cannot follow a
  customer into the shop.

Install (live has `point_of_sale` already; `--skip-auto-install` keeps
`pos_loyalty`/`pos_discount` uninstalled, which is the desired state):

```bash
docker compose --env-file deploy/bundle/.env exec -T odoo \
    odoo -c /var/lib/odoo/odoo.conf -d vuma_retail -i vuma_pos_policy \
    --stop-after-init --workers=0 --skip-auto-install
docker compose --env-file deploy/bundle/.env restart odoo
```

Verified live 2026-11-08: module installed `20.0.1.0.0`; `pos.config`,
`pos.session` and `pos.order` counts still 0 (no till opened yet); a shell
probe (rolled back) showed a new config forced to `manual_discount=False`,
`module_pos_discount=False`, `restrict_price_control=True`, all three
policy-breaking writes rejected with `UserError`, a `discount=10` POS line
rejected with `ValidationError` and a zero-discount line accepted; no cap or
price-list fields exist on any POS model; the production POS asset bundle
compiles with the policy JS in it. The unit suite is 6 tests green
(`vuma_pos_policy`) plus the full 154-test `vuma_retail_ops` suite green with
POS installed.

## Mixed basket POS (deployed 2026-11-05)

`vuma_pos_mixed_basket` gives the till one basket for both trading companies:
one total, one payment, then two company sales, two invoices and two till
slips from a single checkout. Setup (create the till on Trade Rite, switch on
**Mixed Basket Till** in its settings, make cashiers members of both
companies) is described in
`custom-addons/vuma_pos_mixed_basket/README.md`.

Deploy was a **first install**, so it also pulled in the dependencies
`point_of_sale` and `pos_stock` (the live database had no POS before). The
usual update path from here is the standard snippet above with
`-u vuma_pos_mixed_basket`; the module's `init()` re-widens the company
record rules on every run, so statement access stays fixed automatically.
After a deploy, hard-refresh the browsers (Ctrl+Shift+R) so they pick up the
new frontend bundle.

### One-time live-database repairs done during that install

The install failed three times until the live database was repaired — each
failure rolled back cleanly. These are **already done**; they only need
redoing if the database is ever restored from a backup taken before
2026-11-05:

1. **`digest.digest_digest_default` was missing** (the default periodic digest
   had been deleted), and `point_of_sale`'s data file hard-references it.
   Recreated by loading `digest/data/digest_tips_data.xml` in `init` mode via
   `odoo shell`, then set to `deactivated` so the digest cron mails nobody.

2. **`loyalty.gift_card_program` (plus its reward and rule) had been deleted**,
   and `pos_loyalty` (auto-installed next to `point_of_sale`) references the
   program. Recreated **archived** (`active=False`) so the gift-card flow
   stays off for the business while the xmlid anchor exists. `pos_loyalty`
   itself remains uninstalled — that is the desired state.

3. **`pos_sale` was not installed while `pos_repair` was** (auto-install
   asymmetry), and `pos_repair`'s picking override reads
   `pos.order.line.sale_order_line_id`, a field only `pos_sale` defines —
   every POS picking would have crashed. Installed `pos_sale` explicitly;
   live now has the same `pos_sale` + `pos_repair` + `pos_stock` combo as the
   validated dev database.

Verified after deploy: modules installed (`point_of_sale`, `pos_stock`,
`pos_sale`, `vuma_pos_mixed_basket`; `pos_loyalty` uninstalled), statement
rules 534/538 widened, both frontend bundles (debug and minified) compile and
contain the mixed-basket code, and the end-to-end script
`ops_check_vuma_mixed_basket_pos.py` run against live passes all 57 checks
(and rolls back — it leaves no data behind).

## Database fixes over HTTP (no SSH required)

Admin JSON-RPC works from any machine:

```
POST https://102-68-97-93.sslip.io/web/dataset/call_kw
Content-Type: application/json
```

with the admin session cookie. Log in first at `/web/login` (root URL), then
use `call_kw` calls (`model`, `method`, `args`, `kwargs`).

## Company record rules (fixed 2026-11-01)

**Symptom:** opening *Costing & Pricing Settings* (search `/costing`) showed

> Access Error — Sorry, Administrator (id=2) doesn't have 'read' access to:
> - Inventory Route (stock.route)

**Cause:** `ir.access` restriction rules had lost their shared-record branch.
They read `[('company_id', 'in', company_ids)]` instead of the standard
`[('company_id', 'in', company_ids + [False])]`, so every record with
`company_id = NULL` (like the shared MTO route read by
`stock.models.res_config_settings._compute_replenish_on_order`) became
unreadable — even for admin. 68 rules were affected (stock, purchase, sales,
CRM, projects, HR, MRP, fleet).

**Fix:** `ops_fix_company_rules.py` widens each broken rule to the
both-companies pattern already used elsewhere in this database:

```
['|', '|', (field, '=', False),
      (field, 'parent_of', company_ids),
      (field, 'in', [466, 467])]
```

Run locally with:

```bash
./venv/bin/python odoo/odoo-bin shell -c odoo.conf -d vuma_retail \
    --no-http < ops_fix_company_rules.py
VR_APPLY=1 ./venv/bin/python odoo/odoo-bin shell -c odoo.conf -d vuma_retail \
    --no-http < ops_fix_company_rules.py
```

The live database was repaired over JSON-RPC on 2026-11-01 (0 broken rules
remaining). Verify with:

```sql
SELECT count(*) FROM ir_access
WHERE group_id IS NULL AND active
  AND domain ILIKE '%company_ids%'
  AND domain NOT ILIKE '%False%'
  AND domain NOT ILIKE '%466%';
```

## Settings app-list sidebar (fixed 2026-11-01)

**Symptom:** on *Costing & Pricing Settings* (and any Settings page) a second
navigation column (General Settings, CRM, Sales, …) appeared between the black
Vuma sidebar and the form.

**Cause:** Odoo's settings form renders its own app list
(`.o_setting_container > .position-sticky`) next to the form. The Vuma sidebar
already navigates apps, so the column is duplicate navigation.

**Fix:** `cognify_admin_shell` 1.3.8 adds

```scss
body.o_vuma_has_sidebar .o_setting_container > .position-sticky {
    display: none !important;
}
```

Until the code update is deployed, the same rule is injected on the live
database by an `ir.ui.view` named **"Vuma: hide Settings app sidebar"**
(inherits `web.layout`, id 4281 on live / 4285 locally). It can be removed once
the module is upgraded on the server.

