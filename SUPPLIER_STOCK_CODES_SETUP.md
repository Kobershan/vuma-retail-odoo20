# Supplier stock codes and multi-supplier RFQs

One item can be linked to **any number of suppliers**, and every supplier can
use its **own stock code** and description for that item. The supplier code is
used on the request for quotation and printed on the RFQ PDF.

## Capturing the codes

Open the item in **Inventory → Products** (or **Purchase → Products**) and go
to **Suppliers & Codes**.

Each line is one supplier stock code:

| Field | Meaning |
|---|---|
| **Vendor** | The supplier. |
| **Vendor Product Code** | That supplier's own stock code for the item. |
| **Vendor Product Name** | The description the supplier uses. |
| **Variant** | Optional: use a different code for a specific pack size. |
| **Quantity / Unit** | The supplier's minimum quantity and unit. |
| **Unit Price / Discount** | The supplier's price. |
| **Lead Time** | Days from order to receipt. |
| **Start / End Date** | Price validity. |

There is no limit on the number of supplier lines or codes. The same supplier
can appear more than once when it uses different codes for different packs, or
when it has quantity price breaks.

All supplier codes can also be reviewed from
**Vuma Retail → Procurement → Supplier Stock Codes**.

## Requesting quotations

On **Suppliers & Codes**, click **Request Quotations from Suppliers**.

The wizard lists every supplier code for the item. Tick the suppliers you want
to request, adjust quantities if needed, and click **Create RFQs**.

- One RFQ is created **per supplier**.
- Each RFQ line carries that supplier's own stock code, description, pack,
  quantity, price and lead time.
- If the same supplier has several selected codes, they are placed on the same
  RFQ as separate lines.
- Tick **Email Each RFQ** to email the RFQ to every selected supplier after it
  is created. Suppliers without an email address are left as draft RFQs with a
  note on the RFQ.

## On the RFQ

The supplier code is visible on the RFQ line and printed under the product
description on both the request-for-quotation and purchase-order PDFs.

The line also stores a link to the exact supplier pricelist record it came
from, so it is always possible to see which supplier code and price was used.

## Applying the change

The feature is part of `vuma_retail_ops` version 1.5.0.

```bash
venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
    --stop-after-init -u vuma_retail_ops
```

Restart Odoo afterwards so the new Python code is loaded.
