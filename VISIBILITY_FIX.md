# Sales Visibility and Company Scope

## What was wrong

Records created by another user were disappearing for two separate reasons.

### 1. Hidden default filters in the menu actions

| Menu | Standard default | Effect |
| --- | --- | --- |
| Quotations | `search_default_my_quotation` | Shows only quotations where **you** are the salesperson. |
| Sales Orders | `search_default_sales` | Shows confirmed orders only; drafts and sent quotations are hidden. |
| Customer Invoices | `search_default_out_invoice` / `out_receipt` | Hides credit notes and other customer documents. |
| Journal Entries | `search_default_posted` | Hides draft journal entries. |

These defaults are fine for a single-user desktop, but in a shared back
office they make a record created by somebody else vanish even after F5.

### 2. The custom company scope and My Company

The custom **Both Companies** scope activates only Trade Rite (`466`) and
Siyaya DC (`467`). Historically it did not include **My Company** (`1`) — the
website company where online orders were originally created — which is why a
user with All Documents access could still see none of the website's
documents when that scope was active.

My Company has since been **permanently removed**. Trade Rite and Siyaya DC
are now the only companies in the database, so **All Companies** is exactly
the same set as **Trade Rite + Siyaya DC**. See
[My Company removal](#my-company-removal-2026-10-21) below for what was
deleted and what was preserved.

## Company scope rules (v2.2.0)

The companies selected in Odoo's company switcher (`allowed_company_ids`)
are now the **capture boundary**, not just a list filter.

| Scope | What the user sees | What the user can capture |
| --- | --- | --- |
| All Companies | Trade Rite + Siyaya DC | Any single company in scope |
| Trade Rite + Siyaya DC | Both trading companies | Either company, plus mixed baskets, cross-company collections and crediting |
| Trade Rite | Trade Rite only | Trade Rite documents only |
| Siyaya DC | Siyaya DC only | Siyaya DC documents only |

- A sales order, invoice, journal entry, payment or cash-collection row may
  only be created, moved or posted for a company that is in the active scope.
- A normal sales order may only use its own company's stock. Mixed-basket
  quotes, cross-company cash collection and cross-company crediting require
  **both** Trade Rite and Siyaya DC to be active.
- The "New Mixed Basket" button and the cross-company product picker are only
  available when both trading companies are active.
- The credit wizard lists only invoices from the active scope and re-checks
  the scope again when the credit notes are created.
- There is **no automatic widening** to All Companies. A user who switches to
  Trade Rite stays in Trade Rite until they choose another scope.
- Refusals are actionable: the error names the active scope and the company
  (or "Trade Rite + Siyaya DC") the user must switch to.

## What changed

### `vuma_multi_tenant` 2.2.0

- Added unfiltered, cross-company actions and menus:
  - All Quotations
  - All Sales Orders
  - All Customer Invoices
  - All Payments
  - All Vendor Bills
  - All Journal Entries
  - All Journal Items
- The existing Vuma Cross-Company menus now point at these actions instead
  of the filtered Odoo actions. Their labels no longer say "(All Companies)":
  the lists already follow the active company scope.
- Added `models/company_scope.py` with the shared scope helpers used by every
  guard.
- Enforced the scope on sale orders and lines, invoices/journal entries,
  payments, cash-collection rows and posting, and credit-note creation.
- The company switcher offers **All Companies**, **Trade Rite + Siyaya DC**,
  **Trade Rite**, and **Siyaya DC**. The active scope is remembered; it is
  not silently widened on the next load.
- Added a company switcher inside the Vuma sidebar as well as the standard
  Odoo navbar switcher.

### `cognify_admin_shell` 1.1.2

The sidebar links now open the unfiltered Vuma menus:

- Quotations
- Sales Orders
- Customer Invoices
- Payments
- Vendor Bills
- Journal Entries
- Journal Items

The sidebar also carries the Vuma scope switcher, so the visible list and the
capture scope can be changed from the same place.

### `cognify_admin_shell` 1.2.0

Each company now has a **Vuma Background Colour** in Settings > Companies,
using the browser's native colour picker. The value is added to the web session
for every allowed company, so the shell can theme itself on first paint without
an extra RPC.

- The top navbar, control panel, canvas and Vuma sidebar take on the active
  company's colour. The company colour also appears as a dot in both company
  switchers and as a dot beside each scope in the sidebar menu.
- When several companies are active, the navbar/control panel/sidebar show a
  hard-stop gradient of all their colours. This makes a mixed scope visually
  different from a single-company scope.
- The colour is validated as a six-digit hex value, so it can only be used as a
  colour and cannot inject arbitrary CSS.
- Trade Rite defaults to blue `#2563EB` and Siyaya DC to orange `#EA580C` on
  upgrade. Both can be changed in the company form at any time.

**No record rules, company assignments, or user permissions were changed.**
Users still only see companies and documents they are allowed to see.

## Verification

- Module upgrade completed with `0 failed, 0 error(s)`.
- `vuma_multi_tenant` test suite: **27 tests, 0 failed, 0 errors**, including
  the new `tests/test_company_scope.py` coverage:
  - trading-company detection and scope error messages;
  - mixed-basket availability/default/confirm gating;
  - sale-line stock-source enforcement and normal-order confirmation;
  - invoice create/write/post guards, including the company implied by the
    journal;
  - payment create/post guards, including the company implied by the journal;
  - cash-collection row and cross-company posting guards;
  - credit-wizard filtering and scope re-check.
- `cognify_admin_shell` test suite: **6 tests, 0 failed, 0 errors**, covering
  colour storage, hex validation, the company-form picker, and the session-info
  payload.
- The visibility tests still pass:
  - the seven menus point at the new actions;
  - no action carries a `search_default_*` filter;
  - the action domains cover drafts, refunds, receipts, journal entries, and
    journal items.
- Live verification after My Company removal (2026-10-21):
  - only two companies remain: Trade Rite (`466`) and Siyaya DC (`467`);
  - 26 users are active, all with Trade Rite as their default company and
    23 of them with Siyaya DC also allowed;
  - the website is now owned by Trade Rite and the service returns HTTP 200
    for `/web/login`;
  - no `company_id = 1` rows remain in any table.
- Trade Rite is blue `#2563EB` and Siyaya DC is orange `#EA580C`; both are
  live and can be changed in the company form.
- An authenticated test session returned both colours in
  `user_companies.allowed_companies`, and the served `web.assets_web` bundles
  contained the theme JS, the colour variables, the company-switcher dot, and
  the sidebar scope dots.
- The new backend asset bundle was generated and contains the updated
  company switcher, sidebar code, and company theming.
- The service is healthy: `/web/login` returns HTTP 200 and `/vuma` returns
  its normal redirect.

### Notes

- **Vendor Bills** uses Odoo's standard bill domain, which also includes
  `in_receipt` records. The 872 draft receipts formerly in My Company were
  removed with it, so the list now only contains the trading companies'
  current data.
- Six legacy/demo users (`mia.anderson`, `noah.bennett`, `priya.raman`,
  `tomas.silva`, `aisha.khan`, `luc.moreau`) still have **Own Documents Only**
  and see only their own records. They also lack accounting access, so they
  cannot open payments. The operational users (admin, `junaid`, `augustin`,
  `traderite.dc`, and the demo sales/staff users) have All Documents and see
  the shared records. Changing those six users' permissions was not done
  without approval.

## My Company removal (2026-10-21)

My Company (`res.company` id `1`) and its records were deleted permanently
after a full `pg_dump` backup. The operation ran in one transaction with
safety gates; the backup is the rollback point if anything is ever needed.

What was preserved:

- All 25 existing user accounts were reassigned to Trade Rite, and every
  user's `company_ids` keeps Trade Rite; the 23 users who already had Siyaya
  DC keep it as well.
- `base.main_company` now points to Trade Rite (`466`) and
  `base.main_partner` to Trade Rite's partner (`3391`).
- The existing **Vuma Retail** website and its website-specific attachments
  were reassigned to Trade Rite rather than deleted. Odoo's website module
  requires at least one website; deleting the only one returned HTTP 500 for
  `/web/login`.

What was deleted with My Company:

- all journal entries, invoice and payment records, expenses, sales and
  purchase orders, stock moves/quants/pickings, taxes, journals, fiscal
  positions, its warehouse and locations, its HR records, its payment
  providers, and its mail messages and XML IDs;
- the My Company partner (`res.partner` `1`) and its company-scoped records;
- the My Company-owned attachments whose target records were deleted.

Post-removal checks:

- only `Trade Rite` and `Siyaya DC` remain in `res.company`;
- `base.main_company` resolves to Trade Rite and `base.main_partner` resolves
  to Trade Rite's partner;
- no rows with `company_id = 1` remain;
- the service is active and `/web/login` returns HTTP 200.

### Dashboard and shared-attachment repair (2026-10-21)

Deleting every attachment with `company_id = 1` also removed files whose
target records still existed: dashboard definitions, product images, partner
avatars, menu icons and similar assets. Their `company_id` was My Company only
because that was the active company when they were uploaded. The dashboard
endpoint then returned HTTP 500 with `JSONDecodeError: Expecting value: line 1
column 1` for every company scope.

Repaired from the pre-deletion dump and the module source files:

- all 15 `spreadsheet.dashboard` definitions were restored (the seven
  Management dashboards from `cognify_management_reports/data/files`, the
  eight standard Odoo dashboards from their modules);
- 764 attachments whose target record still exists were re-linked, including
  195 product-template images, 195 product-image records, 130 partner images,
  menu/module icons and website assets. Attachments whose target records were
  My Company records stayed deleted;
- every dashboard serialises successfully with Trade Rite only, Siyaya DC only,
  and both companies active.

## After deploying

1. Hard-refresh the browser once (`Ctrl+Shift+R`) so it loads the new backend
   asset bundle.
2. Check the colour at a glance. Trade Rite and Siyaya DC start with blue and
   orange respectively; change them in **Settings > Companies > (company) >
   Vuma Background Colour**. Reload the page after saving the new colour.
3. Open the company switcher in the navbar or the Vuma sidebar and choose the
   scope you need. The label shows the scope that is actually active; a
   custom selection shows the current company's name.
4. To see a single company's work, choose **Trade Rite** or **Siyaya DC**.
   To work across both, choose **Trade Rite + Siyaya DC**.
5. To see only your own quotations, confirmed orders, or posted entries, add
   the normal Odoo search filters manually. Nothing is hidden by default.
