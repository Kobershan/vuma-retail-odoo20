# Arch Supplier File Mapping & Contacts

The **Creditors** tab in `/vuma/import` now has a seeded **Arch Creditors**
mapping profile built from the Arch supplier export. The profile matches on
the exact supplier header signature and can be applied to new uploads; the
same rules are also built into auto-map, so a file still maps without the
profile.

## Column mapping

| Supplier file column | Our target | Stored on |
|---|---|---|
| `Number` | `supplier_code` | `res.partner.ref` (Creditor / Supplier Code, upsert key) |
| `Account Name` | `business_name` | `res.partner.name` |
| `Contact1` | `contact_person` | First child contact partner (Contact 1) |
| `Contact2` | `contact_2_name` | Second child contact partner (Contact 2) |
| `Group` | `creditor_group` | Supplier Group (`vuma_supplier_group_ids`) and legacy `vuma_creditor_group_ids` (fallback when Group Name is blank) |
| `Group Name` | `creditor_group` | Supplier Group (`vuma_supplier_group_ids`) and legacy `vuma_creditor_group_ids` (wins over Group) |
| `Type` | `supplier_type` | `vuma_supplier_type` (`Direct Supplier` or `Buying Group`) |
| `Telephone No` | `phone` | `res.partner.phone` |
| `Fax No` | `fax` | `res.partner.fax` (new field) |
| `Currency` | `currency` | `property_purchase_currency_id` when the currency exists; raw code in `vuma_import_currency` |
| `Exchange Rate` | `exchange_rate` | `vuma_import_exchange_rate` (reference only) |
| `Total Balance` | `current_balance` | `vuma_import_opening_balance` (reference only) |
| `PCNSort` | `pcn_sort` | `vuma_pcn_sort` (reference only) |
| — (upload company) | preview **Company** column | `res.partner.vuma_company_id` (and on child contacts) |

`Group Name` is preferred over `Group` when both are present, mirroring the
customer Group Name / Group fallback. The **Company** column is appended to
the preview for every imported supplier row (showing the company chosen under
**Upload to company**), and the same reference is stored on the supplier and
all its contact partners. The supplier list already shows the Company column
(`vuma_company_id`).

## Up to 15 contacts per supplier

The Creditor schema accepts 15 contact slots (`Contact1`..`Contact15`). Slot 1
uses the existing `contact_person` target so older files keep working. Every
slot can carry its own details:

| Field group | Target pattern | Stored on child contact |
|---|---|---|
| Name | `contact_person` (slot 1) / `contact_N_name` | `name` |
| Email | `contact_N_email` | `email` |
| Phone | `contact_N_phone` | `phone` |
| Work number | `contact_N_work_number` | `work_number` (new field) |
| Mobile | `contact_N_mobile` | `mobile` (new field) |
| Fax | `contact_N_fax` | `fax` (new field) |
| Job title | `contact_N_position` | `function` |
| Notes | `contact_N_notes` | `comment` |

Common header spellings are auto-mapped for every slot, e.g. `Contact 3 Name`,
`Contact 3 Email`, `Contact 3 Phone`, `Contact 3 Work Number`,
`Contact 3 Mobile`, `Contact 3 Fax`, `Contact 3 Job Title`,
`Contact 3 Notes`, as well as compact forms such as `Contact3`,
`Email3`, `Phone3`, `WorkNumber3` and `Mobile3`.

Contacts are ordinary child `res.partner` records (`type='contact'`), so they
behave like any other Odoo contact. Re-uploading a file updates the existing
contacts in place instead of duplicating them. Supplier contacts do not have
the customer email requirement, so a name or phone-only contact is still
imported. On the supplier form, the **Creditor** tab now includes a
**Supplier Contacts** list showing all 15 contact fields.
