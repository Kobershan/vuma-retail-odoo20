# Supplier Groups

Supplier Groups are the supplier-side mirror of **Customer Groups** and live
under **Creditors → Supplier Groups** and **Creditors → Supplier Groups Board**.
They are a dedicated `vuma.supplier.group` model so suppliers can be grouped
for segmentation, reporting, terms and account management the same way
customers are.

## Group fields

| Field | Meaning |
|---|---|
| Group Name | Required group name |
| Code | Optional short code |
| Sequence | Order in lists and board columns |
| Default Rebate / Discount (%) | Suggested rebate / discount for the group (0–100) |
| Active | Archive completed groups |
| Description | Free-text notes |
| Suppliers | Another group of member suppliers; **Allocate Suppliers** opens the wizard |
| Supplier Count | Number of suppliers currently in the group |

The supplier form (Creditor tab), supplier list and supplier search all have
the **Supplier Groups** field (`res.partner.vuma_supplier_group_ids`), with a
Supplier Group search field and group-by option. The existing Creditor Groups,
Categories and Departments classifications remain available alongside it.

## Allocating suppliers

* **From a group** — open **Creditors → Supplier Groups**, open a group and
  click **Allocate Suppliers**.
* **From the supplier list** — select one or more suppliers → **Action** →
  **Add to Supplier Group** / **Remove from Supplier Group**.
* **From the board** — see below.

The allocation wizard (`vuma.supplier.group.allocate.wizard`) supports add and
remove modes, shows current group members and selected count, and can load
suppliers using optional filters:

* Upload Company;
* Supplier Type (Direct Suppliers / Buying Groups);
* Text search over supplier name, code, email, phone and city.

Click **Load Matching Suppliers**, refine the selection, then **Add Selected
to Group** or **Remove Selected from Group**. Only top-level supplier accounts
(`supplier_rank > 0`) can be allocated.

## Drag-and-drop Supplier Groups Board

**Creditors → Supplier Groups Board** uses the same reusable board as Customer
Groups:

* one **Unassigned** column plus one column per Supplier Group;
* drag a supplier from Unassigned into a group to add it;
* drag from one group to another to **move** it (removes it from the source);
* drop on **Unassigned** to remove the supplier from all supplier groups;
* click cards or tick checkboxes to select several cards, optionally
  **Select all shown**, then drag any selected card to move all selected
  suppliers together;
* **Add Group** creates a new supplier group directly on the board;
* **Manage Groups** opens the Supplier Groups list;
* search matches name, supplier code, email, phone, city or street;
* each card shows supplier code, city, supplier type / buying group, upload
  company and other groups the supplier belongs to.

The board action tag is `vuma_retail_ops.supplier_group_board`; the JS
configuration is registered in
`static/src/js/customer_group_board.js` and backed by
`vuma.supplier.group.vuma_group_board_snapshot`, `vuma_group_drop_suppliers`
and `vuma_board_quick_create`.

## Permissions

All internal users can read Supplier Groups. Sales representatives, Ops
managers, Creditors clerks, Finance managers, Owner and System can create/edit
groups and allocate suppliers, matching Customer Groups.

## Supplier import

The Arch supplier import target `creditor_group` (`Group` / `Group Name`)
find-or-creates a **Supplier Group** as well as the legacy Creditor Group
classification, so imported supplier groups immediately appear on the Supplier
Groups list and board. Group Name wins over Group when both are present.

## Verification

```bash
./venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
  -u vuma_retail_ops,vuma_import_middleware \
  --stop-after-init --test-enable \
  --test-tags=/vuma_retail_ops:TestSupplierGroupBoardAndAllocation,/vuma_import_middleware \
  --workers=0 --http-port=8169
```

Tests cover board snapshots, single and batch drag/drop moves, quick create,
allocation wizard filters/add/remove, supplier-only validation, group button,
bulk list actions, board action and menus, plus the import mapping into
Supplier Groups.
