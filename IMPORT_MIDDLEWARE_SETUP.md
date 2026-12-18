# Vuma Import Middleware — Odoo 20 setup & usage

Module: `custom-addons/vuma_import_middleware`

---

## What it does

A drag-and-drop import page for spreadsheet exports coming out of an
external ERP/POS (Arch today, anything tomorrow). The middleware does four
things and shows its work at every step:

| Step | What happens |
| --- | --- |
| Upload | `.xls` / `.xlsx` / `.csv` only (extension **and** magic bytes checked), 20 MB cap, 50 000-row cap. |
| Header detection | Scans the first 30 rows for anchors (`Product Code`, `Account Name`, `Description`, …). The row with the most anchors wins; everything after it is data. Title rows above the header are ignored. |
| Auto-Map | A saved **mapping profile** for the source ERP is applied first, then built-in rules, then exact column-name matches, then fuzzy matching (≥ 0.75 similarity). One target field can only be claimed once. |
| Upload to Server | Every cell is cleaned (codes stay text, currency becomes a number, booleans become true/false), then rows are upserted into Odoo in batches of 500, each row inside its own savepoint. |

Nothing is written until **Upload to Server** is pressed. The preview shows
the first 5 transformed records live while you adjust the mapping.

---

## Commands

```bash
cd /home/kob/Documents/vuma-retail

# Install
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail -i vuma_import_middleware \
    --stop-after-init --workers=0 --http-port=8169

# Upgrade
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail -u vuma_import_middleware \
    --stop-after-init --workers=0 --http-port=8169

# Tests — rolls back, leaves no data behind
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail -u vuma_import_middleware \
    --stop-after-init --test-enable --test-tags=/vuma_import_middleware \
    --workers=0 --http-port=8169
```

The tests also run against a throwaway clone of `vuma_dev` — note the
`--dbfilter` override, otherwise `odoo.conf`'s `dbfilter = ^vuma_retail$`
rejects the clone when the HTTP tests open a session:

```bash
export PGPASSWORD=…
psql -h localhost -U odoo -d postgres -c "DROP DATABASE IF EXISTS vuma_imp_test"
psql -h localhost -U odoo -d postgres -c "CREATE DATABASE vuma_imp_test TEMPLATE vuma_dev"
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_imp_test -i vuma_import_middleware \
    --stop-after-init --test-enable --test-tags=/vuma_import_middleware \
    --workers=0 --http-port=8169 --db-filter='^vuma_imp_test$'
```

---

## Using the tool

Open **Data Import** from the `/vuma` dashboard (or go straight to
`/vuma/import`).

1. **Drop a file** — the picker only accepts `.xls`, `.xlsx` and `.csv`.
   A wrong extension or a renamed non-spreadsheet is rejected on both the
   browser and the server.
2. **Check the header row** — the page shows which row was detected as the
   header and how many data rows follow. The schema (Products or Debtors)
   is detected from the column names; you can switch it, and Auto-Map runs
   again.
3. **Review the mapping** — the left column is what the file calls each
   column, the right is the Odoo field it feeds. Badges show where each
   suggestion came from:

   | Badge | Meaning |
   | --- | --- |
   | profile | came from the saved mapping profile for this source ERP |
   | rule | built-in default rule (e.g. `Product Code → barcode`) |
   | exact | column name matched an Odoo field label exactly |
   | fuzzy | similarity match (≥ 0.75) |
   | manual | you chose it yourself |
   | ignored | the profile explicitly ignores this column |
   | none | not mapped |

   Required Odoo fields that are still unmapped are shown in red and the
   commit button stays disabled until they are satisfied. A target field
   can only be used once — picking it for a second column clears the first.
4. **Watch the preview** — the first 5 records, already cleaned and
   transformed, update 300 ms after you stop changing the mapping.
5. **Upload to Server** — returns created / updated / skipped counts plus
   per-row errors and warnings (capped at 50 messages).

### Mapping profiles

A profile remembers the mapping for one source ERP's export, keyed by the
header row (`name` + `schema_type`):

* On upload the file's headers are matched against every profile for the
  detected schema. A profile matches when **at least 60 %** of its own
  headers are present in the file; ties go to the most recently used one.
* Columns the profile knows but has no line for are **explicitly ignored**
  — the built-in rules do not sneak them back in.
* Columns the profile has never seen fall through to the normal auto-map.
* **Save as Profile** (amber row above the mapping) stores the current
  mapping under a name; saving again with the same name replaces it.
* A successful commit bumps the profile's *uses* and *last used* so the
  next matching file picks the freshest profile.
* Two profiles ship with the module (`noupdate`, seeded once): **Arch
  Products** and **Arch Debtors**. A new customer ERP only needs one
  mapping created; every later upload from that source auto-fills.

---

## What lands in Odoo

### Products (`product.product` / `product.template`)

| Target field | Odoo field | Notes |
| --- | --- | --- |
| `barcode` | `product.product.barcode` | **upsert key** (with `sku` as fallback) |
| `sku` | `default_code` | upsert key when no barcode |
| `product_name` | `name` | required to create |
| `parent_barcode` | `vuma_parent_barcode` (new) | base/parent product code |
| `cost_price_excl` | `standard_price` | wins over `avg_cost_excl` when both map |
| `avg_cost_excl` | `standard_price` | only used when landed cost is absent |
| `selling_price_incl` | `list_price` | |
| `stock_quantity` | warehouse quant | **absolute** set via `inventory_quantity` + `action_apply_inventory()`; unchanged values are skipped; rows for non-storable products warn and skip |
| `category` / `sub_category_1` / `sub_category_2` | `product.category` chain | find-or-create each level; the deepest level becomes `categ_id` |
| `department` | `vuma.department` | explicit value always applied; on **create** the department is derived from the top-level category name; on update without the column it stays untouched |
| `till_item` | `available_in_pos` | only when the POS module is installed |
| `stock_controlled` | `is_storable` | implies storable when a stock quantity is imported |
| `discontinued` | `active` (variant **and** template) | inverted — `Yes` archives the product |
| `description_sale`, `weight` | same names on the template | |

### Debtors (`res.partner`)

| Target field | Odoo field | Notes |
| --- | --- | --- |
| `customer_code` | `ref` | **upsert key**; an unknown code always creates — never a name guess |
| `business_name` | `name` | required to create; also the fallback key when no code is mapped (several partners with the same name = per-row error, nothing guessed) |
| `contact_person` | first child partner `type='contact'` | created/renamed whenever the row carries a contact name; the row's `email` is handed to the child — without one the contact is skipped with a warning (`vuma_retail_ops` requires an e-mail on customer contacts). `is_company` itself is Odoo 20's stored VAT-based compute and is left to Odoo |
| `phone` / `mobile` / `email` / `vat` / `street` / `city` / `zip` | same names | |
| `current_balance` | `vuma_import_opening_balance` (new) | reference value from the ERP — no journal entry is posted |
| `credit_limit` | `credit_limit` | |
| `payment_terms` | `account.payment.term` | find-or-create by `=ilike`, never duplicated |
| `notes` | `comment` | |

New debtors get `customer_rank = 1`. Rows are matched by `ref` first and
fall back to an exact top-level name match only when the row carries no
code.

### Cleaning rules

* **Codes / barcodes** stay strings: `6.3E+11` → `"630000000000"`,
  `123.0` → `"123"`, leading zeros preserved (`007` stays `007`).
* **Currency**: strips `R $ € £`, spaces and grouping commas; `R1 234,56`
  → `1234.56`, `8,50` → `8.5`, `(150.75)` → `-150.75`.
* **Booleans**: `1/0`, `true/false`, `yes/no`, `y/n`, `t/f`, `x`, `on/off`,
  `✓` — anything else (including blank) is left unset.
* Empty cells mean "leave unchanged" on updates and are simply absent on
  creates.

### Commit semantics

* Rows are processed in chunks of **500**, each row inside
  `cr.savepoint()` — one bad row is reported and rolled back, the rest
  still land.
* Duplicate keys **inside one file**: the last row wins, with a warning.
* Errors and warnings are capped at 50 messages; the counters stay exact.
* A commit with zero imported rows is reported, not raised.

---

## Permissions

The page and every JSON endpoint check membership of one of these groups;
everyone else is redirected to `/vuma` (page) or gets 403 (API):

* `vuma_retail_ops.group_vuma_ops_manager`
* `vuma_retail_ops.group_vuma_owner`
* `vuma_retail_ops.group_vuma_finance_manager`
* `vuma_retail_ops.group_vuma_debtors`
* `base.group_system`

Model access is granted to exactly those five groups for
`vuma.import.file`, `vuma.import.profile` and `vuma.import.profile.line`
(`security/ir.access.csv`). The commit path runs with `sudo()` inside the
controller's group gate, so importers do not need product/partner write
access of their own.

---

## HTTP API

All routes are `auth='user'` + the group gate; JSON bodies where noted.

| Method | Route | Body / query | Returns |
| --- | --- | --- | --- |
| GET | `/vuma/import` | — | the page |
| POST | `/vuma/import/upload` | multipart `file` | `{fileId, schemaType, headerRow, headers, rowCount, mapping, confidences, profile, preview, targets, groups, warnings}` |
| GET | `/vuma/import/schema` | `?schema_type=product\|debtor` | target field list with groups/required flags |
| POST | `/vuma/import/automap` | `{fileId, schemaType, profileId?}` | same payload shape as upload |
| POST | `/vuma/import/preview` | `{fileId, columnMappings}` | `{columns, rows}` (first 5, transformed) |
| POST | `/vuma/import/commit` | `{fileId, columnMappings}` | `{created, updated, skipped, errorCount, errors[], warnings[]}` |
| GET | `/vuma/import/profiles` | `?schema_type=` | `{profiles: [{id, name, sourceSystem, useCount}]}` |
| POST | `/vuma/import/profiles/save` | `{fileId, name, sourceSystem, schemaType, columnMappings}` | `{profile: {id, name, sourceSystem}}` |
| POST | `/vuma/import/profiles/delete` | `{id}` | `{deleted: true}` |

`columnMappings` is `{sourceColumn: targetKey}`; unknown source columns
or target keys are refused on commit (the preview is deliberately
lenient).

---

## Files

```
custom-addons/vuma_import_middleware/
├── __init__.py
├── __manifest__.py                       # depends: base, web, product, stock, account, vuma_retail_ops
├── controllers/
│   └── main.py                           # page + upload/schema/automap/preview/commit/profiles endpoints
├── models/
│   ├── import_fields.py                  # vuma_parent_barcode, vuma_import_opening_balance
│   ├── import_mapping.py                 # vuma.import.profile + .line, unique(name, schema_type)
│   └── import_file.py                    # vuma.import.file: upload, automap, preview, commit
├── utils/
│   ├── spreadsheet.py                    # format detect, read, header detection, row cap
│   └── transform.py                      # schemas, default rules, cleaning, auto-map, profile match
├── data/
│   └── arch_mappings.xml                 # seeded Arch Products / Arch Debtors profiles (noupdate)
├── security/
│   └── ir.access.csv                     # 3 models × 5 groups
├── views/
│   ├── import_menus.xml                  # dashboard tile + menu (group_ids)
│   └── import_templates.xml              # /vuma/import page (server-rendered)
├── static/src/
│   ├── css/import_app.css                # all component styles (vi-* classes)
│   └── js/
│       ├── import_app.js                 # vanilla-JS SPA behaviour, no build step
│       └── tailwind.js                   # vendored Tailwind Play CDN v3.4.16 (MIT), offline
└── tests/
    └── test_import_middleware.py         # parsing, auto-map, cleaning, profiles, product/debtor commits, HTTP
```

There is no build step: the page links `import_app.js`, `import_app.css`
and the vendored `tailwind.js` directly with `?v=1` cache-busting. Tailwind
classes only appear in the static markup; everything the JS renders uses
the `vi-*` classes so there is no flash of unstyled content.

---

## Notes on Odoo 20

* `ir.access` no longer has `perm_read`/`perm_write`/… — access rows use
  `operation` (`crud`, `ru`, …) plus an optional `domain`, and reference
  the model by name in `model_id` (same shape as Odoo's own CSVs).
* `ir.ui.menu` uses `group_ids`, not `groups_id`.
* JSON responses are built with `request.make_json_response(..., status=)`.
* Constraints use `models.Constraint(...)` instead of `_sql_constraints`.
* Tests are tagged `@tagged('post_install', '-at_install', MODULE)` and
  use `HttpCase.url_open(..., files=..., json=...)` for the HTTP layer.
