# Pack sizes within one item

Pack sizes are free-form. An item is still one product in the catalogue, but
it can be bought, sold and counted in whatever packs it actually comes in:
`50ml`, `500ml`, `1L`, `25L`, `Pallet`, `6 Pack`, `Box of 37`, or anything
else the shelf or supplier uses.

Each pack is its own stock-keeping variant, so it has its own stock count,
barcode and selling price next to the other packs.

## Saving a pack

1. Open the product (**Inventory → Products**, or **Sales → Products**).
2. Open the **Pack Sizes** tab.
3. Add a row and type:
   - **Pack Name** — exactly as it should appear, e.g. `50ml`, `1L`,
     `Pallet`, `Box of 37`.
   - **Pack Quantity** — how much is in one pack, e.g. `50`, `1`, `480`.
   - **Pack Unit** — what that quantity is written in, e.g. `ml`, `L`,
     `Units`.
   - **Pack Barcode** — optional, if the pack has its own barcode.
4. Fill in the retail price calculator columns (just like the old POS price
   calculator): **Landed Cost (Excl)** is read from the item's Nett Cost ×
   this pack's base units, then type any one of **Markup %**,
   **Markup Value**, **New Selling Price (Excl)** or **New Selling Price
   (Incl)**. The other figures, **Gross Profit %** and **VAT %**, fill
   themselves in. **Current Selling Price** shows what the pack sells for
   now. With **Activate** set to **Now**, the new price is applied to the
   pack variant straight away; set it to **Later** to keep the current price
   until you switch it back.
5. Click **Apply to Variants**.

The item now has one variant per pack. For example:

```
Bulk Paint (50ml)
Bulk Paint (500ml)
Bulk Paint (1L)
Bulk Paint (25L)
Bulk Paint (Pallet)
```

## Quantities and units

The pack quantity is saved in its own unit and converted to the item's stock
unit when the units are compatible:

| Item stock unit | Pack row | Base quantity |
|---|---|---:|
| L | 50ml | 0.05 L |
| L | 500ml | 0.5 L |
| L | 1L | 1 L |
| L | 25L | 25 L |
| Units | 6 Pack, qty 6 | 6 Units |
| Units | Pallet, qty 480 | 480 Units |

If the pack unit is not compatible with the item's stock unit (for example
`50ml` on an item stocked in `Units`), the pack is still saved and gets its own
variant; only the base-quantity conversion is left at zero.

## The shared pack-size library

The shop ships with some reusable examples:

- `Single` (1 Unit)
- `6 Pack` (6 Units)
- `12 Pack` (12 Units)
- `24 Pack` (24 Units)
- `Pallet` (quantity set per item)
- `50ml`, `500ml`, `1L`, `25L` (volume examples)

Find it in **Vuma Retail → Warehouse → Pack Sizes** or
**Inventory → Configuration → Pack Sizes**.

The library is **not a limit**. Typing a new pack name on an item creates a
library entry automatically, so the next item can re-use it. The item still
keeps its own quantity and unit. You can also pick **Saved Pack** on a row to
copy an existing library pack into the row, then change its quantity or unit.

## Existing items

Add **Single** first when converting an item that already has stock. The
conversion keeps the existing variant (and its stock) on the single unit, then
creates the other packs beside it. If Single is not in the list, the current
stock stays on the first pack in the list.

## How stock behaves

- Each pack size is a separate stock line. Selling one 6 Pack reduces only the
  6 Pack stock; it does not touch the singles.
- **Base Units** shows the pack quantity converted to the item's stock unit.
- **Equivalent Base Units** on the pack row shows what the on-hand pack stock
  converts to (five 6 Packs = 30 Units; two 500ml = 1 L).
- **Landed Cost (Excl)**, **Gross Profit %**, **Markup %** and the new selling
  prices move with the item's Costing tab and the pack's quantity/unit.
- In the Android app the product shows the same pack-size pricing table.
  Field reps never receive cost, landed cost, gross profit or markup figures
  from the API; they see only pack sizes, VAT and selling prices.
- The product list has an optional **Pack Sizes** column.
- Purchases, sales, deliveries, stock counts, barcodes and inventory reports
  work on the pack-size variant exactly as they do on any other product.

## Barcodes

Each pack-size variant has its own barcode field. For a simple item (pack size
only) the barcode entered on the Pack Sizes tab is written to the variant. If
the item also has other attributes (for example colour), there is one variant
per colour *and* pack size; set those barcodes on the individual variants.

## Removing a pack size

Delete the row on the Pack Sizes tab and apply the change. If the variant still
has stock or is referenced by a document, Odoo archives it instead of deleting
it, so the history is kept.
