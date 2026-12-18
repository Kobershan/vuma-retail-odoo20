# Product tabs

Double-click a product (Inventory → Products, or Sales → Products) and the
form opens on **General**. The catalogue tabs are, in order:

| Tab | What it is for |
|---|---|
| **General** | Name, type, prices, category, department, and the number and summary of pack sizes. |
| **Details** | References, barcode, tags, units, dimensions, stock figures and free-text notes. |
| **Suppliers & Codes** | Every vendor with that vendor's own stock code and description for the item, pack quantities, prices and lead times. Also creates one RFQ per selected supplier. |
| **Recipes** | The bill of materials (what the item is made of), with every component and quantity. |
| **Labels** | Shelf / price / barcode labels for the item and each pack size, with a print button. |
| **Components** | Every *other* item that uses this stock part, and how much of it each parent requires. |

The standard Odoo **Sales**, **Prices**, **Purchase** and **Inventory** tabs
are still present after these tabs, so no existing product data or add-on
fields become unreachable.

## Departments

Every product can belong to a **Department** (for example Paint, Hardware,
Groceries). The field is on **General** and on the product list/search
(optional column, filter and group-by).

Manage the list in **Vuma Retail → Warehouse → Departments** or
**Inventory → Configuration → Departments**. A department can be shared by
all companies, or tied to one company.

The upgrade that introduced departments also creates one department per
top-level product category (skipping the generic Goods / Services /
Expenses / Deliveries / Donations buckets and the company product buckets)
and assigns products that did not already have a department. Any stock
product still without a department is placed in a shared **General**
department, so every stocked item has one from day one. Change any
assignment afterwards; products already set are never overwritten.

## Recipes and Components

Both directions are read from Odoo bills of materials:

- **Recipes** shows the BOMs where the item is the finished product.
  Click a recipe to edit it, or use **New Recipe**. The component list shows
  every component and the quantity required.
- **Components** shows the BOM lines where the item is the **component**.
  Each row shows the parent item, the recipe, the quantity required and the
  unit.

### Renaming a component

`Component Name` on a BOM line is an optional label. Use it when the same
stock part has a different name in one recipe (for example "Red lid" and
"Blue lid" made from the same lid stock part). The catalogue product itself
is not renamed; the override only applies to that recipe line.

Add or change it in the BOM form: **Recipes → open the recipe → Components →
Component Name**, or in the used-in list.

## Labels

Each label line stores:

- label text (defaults to the pack name, or the product name);
- type: shelf, price, promotion or barcode;
- pack size and variant, if the label is for a specific pack;
- barcode (filled from the pack / variant / product);
- price (filled from the pack price, or the product sales price);
- label size and number of copies;
- a short note, for example "While stocks last".

**Add a Label for Each Pack** creates one shelf label for the base item and
one per configured pack size. **Print Labels** produces an A4 sheet with the
product, pack, price and barcode. Printing updates *Last Printed* and
*Times Printed* on each label.

Labels are also available from **Vuma Retail → Warehouse → Product Labels**.

## Applying the change

The feature is part of `vuma_retail_ops` version 1.2.2 and depends on the
standard Odoo **Manufacturing** (`mrp`) app for recipes and components.

```bash
venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
    --stop-after-init -u vuma_retail_ops
```

The upgrade adds the Department model and field, the Label model and report,
the recipe/component computed fields and the `Component Name` override on
BOM lines, then runs the department migration. Restart Odoo afterwards so
the new Python code is loaded.
