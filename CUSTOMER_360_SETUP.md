# Customer 360

Open **Sales → Customers** (or **Contacts**) and double-click a customer. The
form now opens on the **Customer** page instead of the generic contact page.
The tab is shown only for customers; suppliers and other contacts keep the
standard form.

## What is on the tab

| Section | What it captures |
|---|---|
| **Billing Details** | The account email (mandatory), phone, VAT number, account reference and the full billing address: street address, building/business park/complex, unit/suite/floor, suburb, city/town, province/state, postal code and country. |
| **Delivery Details** | The person who receives deliveries, their phone, the preferred delivery time, delivery instructions, and the primary delivery address (street address, building/business park/complex, unit/suite/floor, suburb, city/town, province/state, postal code and country). |
| **Delivery Addresses** | Any number of additional delivery addresses, each with its building/business park, unit/suite/floor and full street address. These are ordinary Odoo delivery contacts, so they can still be selected on quotations and deliveries. The first address is the primary one shown under Delivery Details. |

Building and unit details are printed as part of the street address on documents
such as invoices and delivery notes, for example *Eastgate Business Park, Unit
12, 12 Samora Machel Avenue*.
| **Account Rating** | The business rating (A–D) and rating notes. The calculated debtor rating from credit control is shown next to it, and **Use Calculated Rating** copies it across. |
| **Groups & Discount** | Any number of customer groups, plus the customer's default discount. |
| **Credit Terms** | The payment term, the shared credit limit (both companies), group exposure, overdue balance, credit hold and free-text credit terms notes. |
| **Contacts** | Any number of people at the customer, each with a job title, email, phone and notes. **Email is mandatory for every contact.** |
| **Payment History** | Every invoice, credit note and customer payment in one list, with totals, outstanding amounts, status and a running balance. Click the open icon to go to the document. |

The button box at the top of the customer form also has **Invoices**,
**Payments** and **Balance** buttons that open the full filtered lists.

The upgrade gives existing customers the default **C** account rating. Change
it on the customer record; the calculated debtor rating is kept separately.

## Email is mandatory

* A customer account cannot be saved from the form without an email address.
* A contact captured under a customer cannot be saved without an email address.
* Integrations that create a customer without sending the `email` key at all
  are not blocked mid-import, but saving an empty email later is refused. This
  lets a data import establish the customer first without losing the record.

## Customer groups

Manage groups in **Vuma Retail → Debtors → Customer Groups**.

Each group has a name, a code, an optional suggested discount, a description
and its customers. Groups are also available in the Contacts search bar and as
a group-by option.

## Customer discount

Set **Customer Discount (%)** on the **Customer** tab. New quotation and order
lines for that customer receive the discount automatically. The salesperson can
still change or remove it on an individual line, and lines that already carry a
discount are never overwritten when the customer is changed.

The discount is also shown on the order as *Customer Discount (%)*.

## Automatic statements

The **Statements** block on the Customer tab controls the debtor statement for
that customer:

| Field | Meaning |
|---|---|
| **Send Statements Automatically** | Opt the customer in to automatic statement emails. |
| **Next Statement Date** | The date the next statement should be emailed. |
| **Last Statement Sent** | Read-only; filled when a statement is emailed. |

Manage all schedules from **Vuma Retail → Debtors → Statement Schedule**.

The daily cron `Vuma: email due debtor statements` checks every customer whose
next statement date is today or earlier. It emails the statement for the
**previous calendar month**, but only when the account has a balance. After
each run the next statement date moves forward by one month. If the chosen day
does not exist in a month, the last day of that month is used.

**Send Statement Now** emails the previous month's statement immediately,
whether or not the account has a balance.

Existing customers are opted in by the upgrade, with the first day of the next
month as their first statement date, so the previous monthly statement run is
not lost.

## Payment history

The history is a read-only view over the accounting tables; it does not copy or
change any documents. It includes:

* customer invoices (`out_invoice`);
* customer credit notes (`out_refund`);
* inbound customer payments.

Only posted documents are included, so the running balance matches the
receivable ledger: invoices add, credit notes and payments subtract. Unposted
invoices and draft payments are available through the **Invoices** and
**Payments** buttons instead.

## Applying the change

The feature is part of `vuma_retail_ops` version 1.5.2.

```bash
venv/bin/python odoo/odoo-bin -c odoo.conf -d vuma_retail \
    --stop-after-init -u vuma_retail_ops
```

Restart Odoo afterwards so the new Python code is loaded.
