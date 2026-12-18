# Vuma POS Discount Policy

The Point of Sale runs on a simple retail rule: **no manual discounts at the
till**, while configured specials keep working.

## What is enforced

| Control | Policy |
| --- | --- |
| Line discount button / discount barcode | Off for everyone |
| Global discount button (`pos_discount`) | Off |
| Product price editing | POS managers only (Odoo *Price Control*) |
| Manual `pos.order.line.discount` from a cached/offline till or RPC | Rejected server-side |
| Pricelist rules, loyalty/promotion rewards, discount-product lines | Allowed |
| Sale orders paid at the till (`pos_sale`) | Allowed at their agreed price |
| Refund lines | Allowed |
| Back-office product/customer maximum-discount caps | **Not applied in POS** |

The account-specific customer arrangements (COD/Account/Intercompany price
lists and the product/customer caps in `vuma_retail_ops`) belong to the back
office.  This module has no dependency on `vuma_retail_ops`, so those rules
cannot follow a customer into the shop.

## Configuring a special

Use a **pricelist rule** on the till's pricelist (for example 10% off a
product or category), or a **loyalty/promotion** programme.  These change the
POS price or create a recognised reward line, so the server-side discount
guard lets them through.

A manager can still authorise a different price with the *Price* button,
because *Price Control* only hides that button from non-managers.

## Install

Install `vuma_pos_policy` after `point_of_sale`.  The post-install hook applies
the policy to every existing till; every newly created till inherits it
automatically.  Trying to switch line discounts, global discounts or price
control back on raises a clear error in Settings.
