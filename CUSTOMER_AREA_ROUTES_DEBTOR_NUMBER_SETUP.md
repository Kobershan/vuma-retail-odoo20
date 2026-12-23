# Customer Debtor Numbers, Areas, Routes & Company Uploads

This covers the customer/routing and spreadsheet-upload changes made in `vuma_retail_ops` **2.7.0** and `vuma_import_middleware` **1.1.0**.

## 1. Debtor / account number

The existing customer reference (`res.partner.ref`) is now presented as the **Debtor / Account Number**:

* **Customer tab** — Billing Details → **Debtor / Account Number** (same field the Arch import writes from its `Number` / debtor number column, so imported debtors already have it).
* **Customer list** — a **Debtor No.** column (optional, shown by default).
* **Customer search** — a **Debtor / Account Number** search field, so typing an account number in the Customers list finds the account.
* **Customer picker on orders/invoices/payments** — typing an account number surfaces the matching debtor first, in addition to normal name/email search.
* **Import mapping** — the `customer_code` target is labelled **Debtor / Account Number**; `Debtor Number`, `Debtor No`, `Account Number`, `Account No`, `Acc Number` all map to it.

## 2. Customer groups vs. areas and routes

**Customer Groups** (`vuma.customer.group`) stay as account groups — for customers with multiple stores, buying groups, etc. They are still under **Debtors → Customer Groups**.

**Areas / Zones** and **Routes** are a separate geographic structure:

* **Debtors → Areas / Zones** — create areas such as *Harare North*, *Bulawayo*, etc. Each area has a code, optional main town, notes, route count and customer count.
* **Debtors → Routes** — each route belongs to an area and has:
  * **Route Team** (`crm.team`);
  * **Route Salesperson / Rep** (`res.users`) — optional; defaults to the team leader when empty;
  * notes and sequence.
* **Customer tab → Area, Route & Team** — choose a customer's **Route** (and/or **Area / Zone**). Assigning a route copies the route's area, **Route Team** and default **Route Salesperson / Rep** onto the customer.
* Changing the team or rep on a route updates every customer on that route, so the team is maintained once on the route instead of changing the rep under each customer.
* Quotations/sales orders for a customer on a route inherit that route team and representative automatically (the standard salesperson fields still exist but the route is the default source).
* **Customer search/list** has Area / Zone, Route and Route Team filters, columns and group-by options; Customer Groups remain separate.
* **Route Plans** (Dispatch → Route Plans) now have an optional **Area Route** field. Selecting it fills the area/town, and **Load Customers** loads customers assigned to that route (falling back to the previous town text match when no route is selected).
* **Delivery Trips** (Dispatch → Delivery Trips) also have an optional **Area Route**. **Load Deliveries** filters customers assigned to that route; without a route it keeps the old town filter.

### Spreadsheet upload: area and route columns

The Debtors import schema now has two optional targets under **Route & Area**:

| Target | Auto-mapped source headers | Result |
|---|---|---|
| `route_area` | `Area`, `Zone`, `Region`, `Territory`, `Route Area`, `Area Name` | Find-or-create `vuma.route.area`; set customer Area / Zone |
| `route` | `Route`, `Route Name`, `Sales Route`, `Delivery Route` | Find-or-create `vuma.route` inside the area and company; set customer Route (which also applies team/rep sync) |

A file with only an Area sets the area; a file with a Route creates/reuses the route and assigns it. Existing route names in the same area/company are reused, so repeated uploads do not duplicate routes.

## 3. Upload to a company

Under **Data Import** (`/vuma/import`):

* Step 1 now asks **Upload to company \*** with a dropdown of the logged-in user's companies (defaults to the current company).
* The selected `companyId` is sent with the upload and commit. Products are created/updated in that company, stock quantities are applied to that company's warehouse, and debtors/routes are created in that company context.
* An existing product owned by a different company is reported per row instead of being moved silently; a shared product (no company) is adopted into the selected company.
* The HTTP API accepts `company_id` on `/vuma/import/upload` and `companyId` on `/vuma/import/commit`; a company the user is not allowed to use is refused. If omitted, the upload record's company (then the current company) is used for backward compatibility.

## 4. Verification

Run on a throwaway clone of the database:

```bash
./venv/bin/python odoo/odoo-bin -c odoo.conf --db-filter='^vuma_features_test$' \
  -d vuma_features_test -u vuma_retail_ops,vuma_import_middleware \
  --stop-after-init --http-port=8099 --workers=0 --test-enable \
  --test-tags '/vuma_retail_ops:TestCustomerAreasRoutesAndDebtorNumber,/vuma_import_middleware:TestImportUtils,/vuma_import_middleware:TestImportDebtors,/vuma_import_middleware:TestImportHttp'
```

* Existing import utility/debtor/HTTP tests plus the new route/area/debtor-number tests pass (28 tests), and the new company-target product test passes.
* Both modules are upgraded on the local `vuma_retail` database (versions `20.0.2.7.0` and `20.0.1.1.0`); the Odoo server was restarted.

## 5. Company reference columns and creditors upload

### Company reference on debtors and creditors
* New field **`res.partner.vuma_company_id`** ("Company") records the company selected under Uploads.
* It is a **reference only** — debtors and creditors remain shared across Trade Rite and Siyaya DC so mixed-basket sales and consolidated statements keep working. Do not confuse it with Odoo's standard `company_id`, which restricts visibility.
* Shown in:
  * Customer tab → Billing Details → **Company** (and Customer Settings);
  * Supplier / Creditor tab → Supplier Profile → **Company**;
  * Customer and Supplier lists → **Company** column (shown by default);
  * Customer/Supplier search → **Company** field and **Company** group-by.
* Every debtor and creditor uploaded in the Data Import tool is stamped with the upload company; re-uploading stamps the latest upload company.

### Company visible on stock and products
* Product list and product variant list show **Company** by default, with Company in the product search and group-by.
* Stock On Hand / stock quant lists show the **Company** column by default (editable quant list and simple quant list); the stock search already groups by Company.

### Creditors upload
* Data Import now has a third tab **Creditors** (schema `creditor`) alongside Products and Debtors. Auto-detection recognises creditor files by `Supplier` / `Creditor` / `Vendor` / `Creditor Code` / `Supplier Name` headings even though they share generic columns with debtor exports.
* Creditor targets: Supplier Code → `ref`, Business Name → `name`, Contact Person, Phone, Mobile, Email, VAT, Street, City, Postal Code, Current Balance → imported opening balance, Credit Limit → credit limit with supplier, Payment Terms → supplier payment terms, Notes.
* Creditors are upserted on `ref` (supplier code) or exact supplier name; new creditors get `supplier_rank = 1`, and an existing customer with the same code is marked as a supplier too.
* Uploads stamp `vuma_company_id` with the selected upload company just like debtors.

### Verification additions
* 32 targeted tests pass on the clone, including new creditor auto-map, creditor commit/update, creditor company-reference, upload company selector and existing import/POS-unrelated tests.

## 6. Customer groups: create, bulk allocate and drag-and-drop board

Customer Groups remain user-defined **account groups** (separate from Areas/Routes). Staff in the Sales, Ops, Debtors, Finance and Owner groups can create and edit them, and every internal user can read groups.

### Allocate Customers from a group
* Open **Debtors → Customer Groups**, open a group and click **Allocate Customers**.
* The wizard lets you optionally filter customers by **Area / Zone**, **Route**, **Upload Company** and text (name, debtor number, email, phone, city), then click **Load Matching Customers**.
* Refine the selected tags if needed and click **Add Selected to Group** or **Remove Selected from Group**.
* The wizard shows how many customers are already in the group and how many are selected.

### Bulk actions on the Customers list
* In **Contacts/Customers** list, select one or more customers → **Action** → **Add to Customer Group** or **Remove from Customer Group**.
* The same wizard opens with the selected customers preloaded; choose the target group and apply.

### Customer Groups Board (drag and drop)
* **Debtors → Groups Board** opens a kanban-style board: one **Unassigned** column plus one column per Customer Group.
* Drag a customer from **Unassigned** onto a group to add it to that group.
* Drag a customer from one group to another to **move** it (removes it from the source group and adds it to the target).
* Drop any customer on **Unassigned** to remove it from all of its customer groups.
* The board has customer search, a **Manage Groups** button (opens the Customer Groups list to create/edit groups), and each card shows debtor number, city, area, route, upload company and any other groups the customer belongs to.
* A customer can still belong to more than one group; multi-group customers appear in each of their group columns and show an **Also in** list.
* The Customers list now shows the **Customer Groups** column by default; the Customer tab still has the Customer Groups field plus a help note.

### Verification
* Run `/vuma_retail_ops:TestCustomerGroupBoardAndAllocation` (board snapshot, add/move/unassign drag-drop operations, wizard filters, add/remove, group button and bulk server actions) together with the route/debtor tests.

## 7. Stock, debtor and creditor classification boards (multi-card drag and drop)

All classifications now use the same drag-and-drop board, with **multi-select**: click cards or tick checkboxes, optionally use **Select all shown**, then drag any selected card into a column to move/allocate all selected items together. Dropping on **Unassigned** removes them from all groups/categories/departments on that board.

### Stock (Warehouse)
* **Warehouse → Product Categories Board** — uses the standard Odoo **Product Categories** (`product.category`). Each product has one category; drag selected products to a category to assign them. **Add Category** creates a new category directly on the board; **Manage Categories** opens the full list/form.
* **Warehouse → Stock Departments Board** — uses the existing **Departments** (`vuma.department`, `product.template.vuma_department_id`). Drag selected stock items into a department; **Add Department** creates one directly.
* **Warehouse → Stock Groups Board** — new **Stock Groups** (`vuma.stock.group`, many-to-many `product.template.vuma_stock_group_ids`). A product can belong to several stock groups. **Add Group** creates a new group; **Manage Groups** opens the Stock Groups list.
* Product form → **General** now shows **Department** and **Stock Groups**; product list and search show/group by Category, Department and Stock Group (shown by default).
* Menus: **Warehouse → Product Categories**, **Departments**, **Stock Groups**, plus the three boards.

### Debtors
* **Debtors → Groups Board** — existing Customer Groups board, now supports multi-card selection/drag and an **Add Group** quick-create box.
* **Debtors → Categories Board** — new user-defined **Customer Categories** (`vuma.partner.classification`, scope `debtor`, kind `category`).
* **Debtors → Departments Board** — new user-defined **Customer Departments** (scope `debtor`, kind `department`).
* Both new boards have **Add Category / Add Department** quick-create and **Manage** buttons; list menus **Customer Categories** and **Customer Departments** are under Debtors.
* Customer tab → **Groups, Price Lists & Discount** shows Customer Groups, Customer Categories and Customer Departments; Customers list columns and search/group-by include all three.

### Creditors
* **Creditors → Groups Board**, **Categories Board** and **Departments Board** — new user-defined **Creditor Groups**, **Creditor Categories** and **Creditor Departments** (`vuma.partner.classification`, scope `creditor`, kind `group` / `category` / `department`).
* Each board supports multi-card drag and drop, quick create directly from the header, and a Manage button; list menus are under Creditors.
* Creditor tab → **Groups & Classifications** shows the three fields; Supplier list columns and search/group-by include them.

### Permissions and notes
* Partner classifications are readable by all internal users and editable by Sales, Ops, Debtors, Creditors, Finance and Owner roles.
* Stock groups are readable by all internal users and editable by Stock Managers, Ops, Owner and System.
* Boards use backend batch methods (`vuma_board_assign`, `vuma_group_drop_customers`) so dragging several cards performs one server call per drop.
* Customer Groups remain separate from Areas/Routes; Categories and Departments are additional account classifications.

### Verification
* 14 targeted tests pass on the test clone: 7 new classification tests (stock categories/departments/groups, debtor and creditor categories/departments/groups, batch customer group drag, quick create, board actions/views) plus the existing customer-group board, wizard and route/debtor-number tests.
* Backend JS/XML/SCSS asset bundle compiles with the reusable `ClassificationBoard` component.

## 8. Customer file: Region / Group columns and the Company column

### Region, Group Name and Group
The Debtors import now maps the customer file columns from the Arch/accounting export as follows:

| File column | Target | Stored on |
|---|---|---|
| `Number` | `customer_code` | `res.partner.ref` (Debtor / Account Number) |
| `Account Name` | `business_name` | `res.partner.name` |
| `Contact Name` | `contact_person` | Contact child partner |
| `Telephone No` | `phone` | `res.partner.phone` |
| `Total Balance` | `current_balance` | `res.partner.vuma_import_opening_balance` (reference) |
| `Credit Limit` | `credit_limit` | `res.partner.credit_limit` |
| `Terms` | `payment_terms` | `res.partner.property_payment_term_id` |
| `Region` | `route_area` | `res.partner.vuma_area_id` (`vuma.route.area`) |
| `Group Name` | `route_area` | `res.partner.vuma_area_id` (fallback when Region is blank) |
| `Group` | `route_area` | `res.partner.vuma_area_id` (fallback when Region and Group Name are blank) |

* **Area groups are Regions, not Routes and not Customer Groups.** `Region`, `Group Name` and `Group` all map to the same `Region / Area / Zone` target; when a row has more than one, **Region wins**, then **Group Name**, then **Group**.
* The old fuzzy match that mapped `Group Name` to `Route` has been removed — importing a customer file never creates a `vuma.route` from these columns unless the file has an explicit `Route` column.
* The mapper allows those three source columns to point at `Region / Area / Zone` together, keeps the preview aligned (showing the combined source and the resolved value), and the saved Arch Debtors profile still matches the new file and falls through to these rules for the extra columns.
* Customer Groups (`vuma.customer.group`) remain separate account groups and are not populated by this file.

### Company column on lists, stock and suppliers
* Every imported row is stamped with the selected **Upload to company** (Trade Rite or Siyaya DC): `res.partner.vuma_company_id` for debtors and creditors, `product.company_id` for stock/products, and the company warehouse `stock.quant.company_id` for the stock quantity.
* **Import preview** now ends with a **Company** column showing the upload target for every row, for Products, Debtors and Creditors.
* **Customers and Suppliers lists** show the **Company** column (`vuma_company_id`) by default, with Company search and group-by.
* **Stock on Hand** (Products → Reporting → Stock → the sidebar's Stock on Hand report, `stock.product_product_stock_tree`) now shows the product's **Company** column by default and has Company group-by.
* **Inventory / Physical Inventory** stock quant lists also show their **Company** column by default.

### Verification
* `vuma_import_middleware` targeted tests pass on `vuma_imp_test` (42 tests), including the exact 10-column customer file (`Number, Account Name, Contact Name, Group Name, Telephone No, Total Balance, Credit Limit, Group, Terms, Region`): all mapped, Region/Group Name/Group → Region with correct fallback, no route created, and the preview Company column = upload company.
* `vuma_retail_ops` views were upgraded on `vuma_retail`; `product.product` Stock on Hand view and `res.partner` list now contain the Company column.
