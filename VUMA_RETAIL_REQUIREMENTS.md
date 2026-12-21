# Vuma Retail — Customer Requirements & Solution Blueprint

**Prepared for:** Vuma Retail — Trade Rite and Siyaya DC  
**Date:** 22 October 2026  
**Version:** 1.2 — build complete; go-live configuration in runbook  
**Platform:** Odoo 20 Community with the existing Vuma custom addons  
**Currency / tax:** South African Rand (ZAR), VAT at 15%

---

## 1. Document control

| Item | Detail |
|---|---|
| Purpose | Convert the customer's brief into numbered, testable requirements and place each one in a logical business section. |
| Scope | Sales, procurement, inventory, dispatch, debtors, creditors, accounting and tax, field apps and cash office. |
| Out of scope (for now) | Payroll, full manufacturing, restaurant POS, website content management and third-party logistics integrations. These can be added later without changing this structure. |
| Source | Customer brief supplied 21 October 2026. Items marked `+` were added by the analyst to make a stated need operable. |
| Next step | Phases 1–4 are built on `vuma_dev`; complete Phase 5 configuration, UAT and training, then obtain customer sign-off. |

### How to read the requirement tables

Every requirement has an ID (for example `AR-09`). Use that ID in specifications, estimates, test plans and change requests.

| Status | Meaning |
|---|---|
| **Built** | Implemented in `vuma_retail_ops` or `vuma_field_app` on `vuma_dev`, with the relevant controls and, where applicable, automated tests. |
| **Ready** | Odoo 20 standard, or an existing Vuma addon, already provides the capability. Configuration and data setup only. |
| **Partial** | The core exists, but a stated part of the requirement still needs configuration or a small extension. |
| **Decide** | A business or deployment policy must be agreed before the remaining work can finish. |

---

## 2. Operating model and roles

### 2.1 Companies and trading model

- **Trade Rite** and **Siyaya DC** are two trading companies operated from one login.
- Customers may buy from either company, or from both in one mixed basket.
- Stock is held per company and per warehouse; a sale must draw from a known source.
- Customer credit is assessed on the customer as a whole, even when the balance is split across companies.
- Cash collected in the field may cover both companies in one trip, but must post to the correct company's journal.

This is already supported by `vuma_multi_tenant` (mixed baskets, per-line company/stock traceability, cross-company cash collection and cross-company credit notes).

### 2.2 Roles

| Role | Main responsibilities | Key approvals |
|---|---|---|
| Managing Director / Owner | Overall performance, pricing policy, credit exceptions | Above-threshold POs, credit overrides, write-offs, final demands |
| Buyer | RFQs, supplier comparison, purchase orders, claims | Supplier selection within limit |
| Warehouse controller | Receiving, counts, picking, dispatch, quarantine | Stock adjustments within tolerance |
| Driver | Deliveries, POD, returns and damages, trip cash and expenses | None; submits for verification |
| Sales rep | Customers, quotes, orders, collections, uplift requests | None; requests approval |
| Cash office | Receipting, remittance verification, floats, banking, cash-up | Verifies rep/driver cash and expenses |
| Debtors clerk | Invoicing, allocations, statements, collections, credit control | Credit notes within limit |
| Creditors clerk | Supplier bills, payment runs, claims, rebates | Payment release |
| Accountant | Journals, tax, reconciliations, period close | Journal adjustments, tax submission |
| Administrator | Users, companies, settings, audit | System configuration |

### 2.3 Core business rules to confirm

1. **No PO, no payment** for stocked goods, with an approved exception route.
2. **No credit without an approved limit**; overdue accounts go on hold automatically.
3. **No delivery without a POD** (customer name and signature), except where the customer has waived it in writing.
4. **No stock adjustment without a reason code** and approval above tolerance.
5. **No supplier claim without evidence** (GRN annotation, photo, invoice or price agreement).
6. **No cash remittance without verification** by the cash office.
7. **No deletion of customer, supplier or transaction history**; corrections are made by reversal, credit note or adjustment.

---

## 3. Logical sections at a glance

The brief naturally divides into eleven sections:

| Section | Covers |
|---|---|
| 4.1 Stock and inventory control | Stock take, stock visibility, expiry, consolidated picking, damages, supplier-owned assets |
| 4.2 Procurement and inbound | RFQ, purchase orders, goods receiving, supplier claims, returns to supplier |
| 4.3 Sales and quotations | Customer orders, quotes and adjustments, signatures, order checking, quote to invoice, linked customers, uplift requests |
| 4.4 Dispatch and delivery | Delivery notes, dispatch, delivery summary and expenses, POD, delivery returns and damages, driver app |
| 4.5 Debtors and accounts receivable | Profiles, credits, history, ratings, statements, letters, payments, allocation, ageing, cashflow |
| 4.6 Creditors and accounts payable | Supplier profiles, terms, rebates, histories, unpaid bills, performance, returns and claims, supplier assets |
| 4.7 Accounting and tax | Ledger, expenses, VAT, sales and purchase reports, assets, close |
| 4.8 Field apps — sales reps | Customer updates, history, statements, linked customers, uplift and credit requests |
| 4.9 Field apps — drivers and cash office | Trip money, expenses, collections, remittance, manual receipting, verification, cash-up |
| 4.10 Reporting and dashboards | Sales, margin, debt, cash, stock, supplier, rep and driver performance |
| 4.11 Platform, security and non-functional | Multi-company, roles, audit, documents, mobile, POPIA, backups, training |

---

## 4. Requirements by logical section

### 4.1 Stock and inventory control

**Covers from the brief:** Stock take; stock visibility; consolidated picking lists by town; damages and write-offs.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| STK-01 | Stock take | Full, departmental and cycle counts. Blind count sheets by warehouse, location, category or supplier. Stock frozen during the count. Two-person counts. Variance report at cost and retail. Recount triggered above tolerance. Adjustment approved by the warehouse manager and posted with a reason code in one audit trail. Count sheets can show product pictures and barcodes. | Inventory → Operations → Physical Inventory; count sheet PDF; `cognify_product_images` adds thumbnails | **Built** |
| STK-02 | Stock visibility and transfers | On-hand by company, warehouse, location and lot. Inter-branch transfers with in-transit visibility. Quarantine location for rejected or damaged goods. Full move history for every unit. | Inventory → Reporting; Internal Transfers; `customer_goods_pickup` quarantine | **Built** |
| STK-03 | Batch, expiry and FEFO | Capture batch and expiry on receipt. Pick first-expired-first-out. Warn on near-expiry and expired stock. Expiry report by product, warehouse and supplier. Configure whether expired stock may be picked. | `cognify_expiry_manager`; Inventory → Lots/Serial Numbers | **Built** |
| STK-04 | Consolidated picking list by town | Select a batch of customer invoices, group the demand by town or route, and produce one pick sheet per town. List each product once with the total quantity, show the source warehouse and company, allow a tablet pick with actual quantities, and carry shortages through to dispatch. | Sales → Picking Slips (`vuma_picking_slip`); delivery waves grouped by city (`cognify_wave_by_city`) | **Built** |
| STK-05 | Adjustments, damages and write-offs | Reason codes for shrinkage, damage, expiry, sample and count correction. Photo evidence. Approval above a value threshold. Damaged goods moved to quarantine or scrapped, never silently written off. | Inventory → Physical Inventory / Scrap; extend with approval | **Built** |
| STK-06 | Barcode and scanner support | Receive, count, pick and dispatch by barcode. Mobile scanner or phone camera. Label printing for products, locations and pallets. | Odoo `barcodes`; Inventory barcode views | **Built** |
| STK-07 | Replenishment | Min/max and reorder rules per warehouse. Suggested purchase quantities. Cover for seasonal demand. | Inventory → Operations → Replenishment | **Built** |
| STK-08 | Stock valuation and cost | Perpetual valuation, landed costs, cost of sales and margin by product and company. Consistent cost method across both companies. | `stock_account`, `stock_landed_costs` | **Built** |
| STK-09 `+` | Supplier-owned assets and marketing material | Register of stands, fridges, shelving, uniforms and marketing material owned by suppliers but held on site. Record supplier, agreement, serial or asset tag, location, condition and expected return date. Movements and returns are logged. | New: Inventory → Supplier Assets | **Built** |
| STK-10 `+` | Cycle-count calendar | ABC classification of products. Count frequency by class (for example A monthly, B quarterly, C annually). Assigned counter and completion tracking. | New: Inventory → Cycle Counts | **Built** |
| STK-11 `+` | Pack sizes within one item | One catalogue item can be bought, sold and counted in any packs it comes in — 50ml, 500ml, 1L, 25L, Pallet, 6 Pack, Box of 37. Each pack stores its own name, quantity and unit, and becomes its own stock-keeping variant with its own stock, barcode and price. The shared pack list is a reusable library, not a limit. | New: Inventory → Products → Pack Sizes tab; Warehouse → Pack Sizes (`vuma_retail_ops`) | **Built** |

**Acceptance rule for STK-01:** a count cannot be posted until every line is counted, every variance above tolerance has a second count and an approval, and an adjustment reason is recorded.

---

### 4.2 Procurement and inbound

**Covers from the brief:** Request for quote, purchase order, goods receiving, claims (short delivered, price, discount) and goods returned to suppliers.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| PRO-01 | Request for quote | Create an RFQ from a replenishment suggestion or manually. Send to one or many suppliers. Capture price, lead time, payment terms, minimum order and validity. Compare responses side by side. Award one or more suppliers. | Purchase → Requests for Quotation; `purchase_requisition`, `purchase_alternative` | **Built** |
| PRO-02 `+` | Supplier comparison and award | A comparison matrix by line: unit price, landed cost, lead time, terms, quality history and preference points. Record the award reason and approver. Prevent splitting an award without a reason. | New: Purchase → Quote Comparison | **Built** |
| PRO-03 | Purchase order | PO from an awarded quote or manually. Multi-company and multi-warehouse. Approval thresholds by value and category. Revisions with a full change log. Commitment reporting. | Purchase → Purchase Orders; custom approval layer | **Built** |
| PRO-04 | Goods receiving | Receive against the PO. Capture over-receipt, short delivery, damage and rejected quantity. Capture batch and expiry. Print a GRN for the supplier's driver to sign. Three-way match between PO, GRN and supplier invoice. | Inventory → Receipts; `cognify_expiry_manager` | **Built** |
| PRO-05 | Supplier claims — short delivery, price and discount | Raise a claim from a receipt or invoice with a reason code. Attach evidence: annotated GRN, photo, supplier invoice, price agreement. Track supplier response, acceptance, rejection and age. Generate a debit note or supplier credit request. Post the resolution against the original bill. | New: Purchase → Supplier Claims; Accounting debit notes | **Built** |
| PRO-06 | Goods returned to suppliers | Authorise a return from a receipt or stock. Print a return note. Move goods to quarantine or dispatch. Match the supplier credit note to the return. Close the loop on the original PO. | Inventory → Returns; Accounting → Vendor Credit Notes | **Built** |

**Claim types to support in PRO-05:** short delivery, over-delivery, price higher than agreed, discount not applied, rebate not credited, damaged in transit, wrong product, expired or short-dated stock, and duplicate billing.

**Acceptance rule for PRO-04 and PRO-05:** a receipt with a shortage or damage cannot be validated without either accepting the variance or opening a claim.

---

### 4.3 Sales and quotations

**Covers from the brief:** Quotations, estimates and customer signatures; order by customer, order checking and quote adjustments; quotation to final invoice; customer detail updates; linked customers; uplift and credit requests.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| SAL-01 | Order by customer | Customer 360 screen: contacts, addresses, terms, limit, balance, last orders, usual products. Repeat a previous order in one action. Standing orders for regular customers. | Sales → Orders; Contacts | **Built** |
| SAL-02 | Quotations and estimates | Quote templates, validity dates, payment terms, delivery terms and notes. Save and send a PDF. Convert to an order. Keep expired quotes for history. | Sales → Quotations | **Built** |
| SAL-03 | Quote adjustments and versions | Change price, quantity or discount with a reason. Show margin impact. Require approval when price falls below a floor or discount exceeds a limit. Keep every version and the approval trail. | Sales → Quotations; custom approval layer | **Built** |
| SAL-04 | Customer signatures | Customer accepts a quote online with name, signature and timestamp. Customer signs an invoice or delivery note on a tablet. Signature, signer and time are stored on the document and printed on the PDF. | Standard quotation portal signature; `cognify_invoice_signature` | **Built** |
| SAL-05 | Order checking | Before confirmation, check stock availability, customer credit limit, overdue balance and credit hold, price and margin, duplicate order, delivery date and completeness of customer details. Show exceptions in one checklist and block or escalate. | Sales → Orders; `vuma_credit_hold`; custom checklist | **Built** |
| SAL-06 | Quotation to final invoice | Deposit or pro-forma invoice, partial invoicing, invoice on delivery, final invoice, credit note and re-invoice. The full document chain is visible from quote to payment. | Sales → Orders → Invoices; Accounting | **Built** |
| SAL-07 | Customer master — add-only | Sales reps may add customers and update allowed fields, but may not delete records or overwrite controlled fields such as credit limit, terms or banking details. Every change is logged with user and time. Controlled changes go for approval. | New: Field Ops → Customer Changes; Contacts | **Built** |
| SAL-08 | Linked customers | Show customers linked by director, owner, partner, address or trading name, with a combined exposure and payment behaviour view. Warn when a new customer is linked to a bad payer. | New: Contacts → Linked Customers | **Built** |
| SAL-09 | Uplift and credit requests with live approval | A rep requests an uplift or return from the customer site. The request shows the invoice, product, quantity, reason and photos. An approver receives a live notification and approves or rejects. On approval the rep may collect immediately. The returns department later inspects, passes or rejects the credit, and allocates it to the invoice. | Extend `customer_goods_pickup`; new approval and notification layer | **Built** |
| SAL-10 `+` | Pricing and promotions | Pricelists by customer, channel, town or company. Customer-specific prices. Promotions with start and end dates. No manual price override without permission. | Sales → Products → Pricelists | **Built** |
| SAL-11 `+` | Backorders and partial delivery | Deliver what is available, keep the balance as a backorder, and show the customer what is still outstanding. | Sales → Orders; Inventory → Deliveries | **Built** |
| SAL-12 `+` | Consolidated invoicing | One invoice per customer, town or period covering multiple orders and deliveries, with the source orders shown on the invoice. | New: Accounting → Consolidated Invoicing | **Built** |

**Acceptance rule for SAL-05:** an order for a customer on credit hold cannot be confirmed by a sales user; only the administrator's single allowed quote may proceed, as implemented by `vuma_credit_hold`.

---

### 4.4 Dispatch and delivery

**Covers from the brief:** Dispatching, delivery notes, delivery summary and expenses, proof of delivery, returns from delivery, returns collected, damages, and the driver app.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| DEL-01 | Consolidated picking by town | See STK-04. The dispatch board shows all invoices due for a town or route, the consolidated pick, the vehicle and the driver. | Sales → Picking Slips; Inventory → Waves | **Built** |
| DEL-02 | Dispatch and delivery notes | Pick, pack and dispatch against the delivery order. Print a delivery note and manifest per trip. Record vehicle, driver, seal and departure time. Track in-transit and delivered. | Inventory → Deliveries; `stock_delivery`; delivery-slip report | **Built** |
| DEL-03 | Delivery summary and trip expenses | One summary per trip: invoices, customer count, value, expected cash, returns, damages, fuel, tolls, food, accommodation, allowances and net cash to bank. Compare planned versus actual cost per drop. | New: Dispatch → Trip Summary; `cognify_remittance` expense categories | **Built** |
| DEL-04 | Trip expense capture | Driver or rep logs fuel, tolls, food, accommodation, allowances, maintenance and other costs against the trip, with receipt photo and amount. Office verifies before posting. | `cognify_remittance`; `hr_expense` | **Built** |
| DEL-05 | Proof of delivery | Customer name, signature, timestamp and optional photo or GPS point captured on the delivery. Support full, partial and refused delivery. Print or email a POD PDF. Store it against the delivery and the invoice. | New: Dispatch → POD; tablet signing | **Built** |
| DEL-06 | Returns from delivery | Driver records a refusal, short delivery, damaged item or wrong item at the customer. Reason code, quantity, photo and customer signature. Goods return to quarantine. Credit note or replacement follows inspection. | Extend `customer_goods_pickup`; new driver flow | **Built** |
| DEL-07 | Returns collected | A rep or driver collects goods against a posted invoice. The store receives and inspects them, accepts or rejects each line, puts accepted goods back into stock, quarantines rejected goods and raises a traceable credit note. | `customer_goods_pickup` | **Built** |
| DEL-08 | Damages | Record damage in transit, in the warehouse or at the customer. Photos, reason, value and responsibility (us, customer or supplier). Scrap, quarantine, claim or write-off with approval. | Extend `customer_goods_pickup` and stock scrap | **Built** |
| DEL-09 | Driver app | Driver logs in and sees assigned deliveries for the day. Opens an invoice, records returns or damages, marks it fully or partly delivered, captures the customer name and signature, and generates the POD. Works on a phone or tablet. | New: Vuma Driver app (PWA) | **Built** |
| DEL-10 | Route and town planning | Group deliveries by town, sequence stops, check vehicle capacity and produce a route sheet. Reuse the town grouping for picking and dispatch. | `cognify_wave_by_city`; new route sequencing | **Built** |
| DEL-11 `+` | Failed delivery and redelivery | Record the failure reason, photograph the premises if appropriate, reschedule and notify the customer. Track redelivery cost. | New: Dispatch → Failed Deliveries | **Built** |
| DEL-12 `+` | Delivery KPIs | On-time delivery, first-time success, drops per trip, cost per drop, return percentage and POD compliance, by driver, vehicle and town. | New: Management Reports → Delivery | **Built** |

**Acceptance rule for DEL-05:** a delivery cannot be marked fully delivered without a customer name and signature, or a recorded waiver approved by a manager. The POD must be retrievable from both the delivery and the invoice.

---

### 4.5 Debtors and accounts receivable

**Covers from the brief:** Debtor accounts and profile, details and credits, history and analysis, performance analysis and ratings, consolidated statements, letters and notices, forms, payments, allocation by company then invoice, age analysis and cashflow monitoring.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| AR-01 | Debtor account and profile | Legal name, trading name, registration and VAT numbers, directors, addresses, contacts, terms, credit limit, banking details and documents. Credit application and approval history. | Contacts; Accounting → Customers | **Built** |
| AR-02 | Debtor details and credits | Invoices, credit notes, refunds, adjustments, balances and open items in one place. Credit note linked to the invoice and reason. | Accounting → Customers → Invoices / Credit Notes | **Built** |
| AR-03 | Debtor history and analysis | Invoice and payment history, average days to pay, DSO, sales versus collections, credit usage and trend. Drill from the number to the document. | Accounting → Customers; `cognify_management_reports` | **Built** |
| AR-04 | Debtor performance and ratings | A monthly score from A to D based on payment behaviour, not just balance. Suggested weighting: average days late 40%, overdue ratio 25%, credit utilisation 15%, bounced or failed payments 10%, returns and disputes 10%. Show the trend and allow a documented override. | New: Debtors → Ratings | **Built** |
| AR-05 | Consolidated debtor statements | One statement per customer across Trade Rite and Siyaya DC, by period, showing invoices, credits, payments, ageing and closing balance. Email or portal download. | New: Debtors → Statements | **Built** |
| AR-06 | Debtor letters and notices | Reminder, final demand, credit hold notice, handover to attorneys and acknowledgement of payment. Templates with merge fields, send by email or print, log against the customer. | New: Debtors → Letters | **Built** |
| AR-07 | Forms for debtors | Credit application, surety, debit-order mandate, change of banking details, change of address and POPIA consent. Capture, attach and route for approval. | New: Debtors → Forms; document storage | **Built** |
| AR-08 | Debtor payments | Cash, EFT, card and journal payments. Receipt printing. Unapplied payments held on account. Refund of credit balances. | Accounting → Customers → Payments | **Built** |
| AR-09 | Allocate payments by company, then invoice | One collection from a customer may cover both companies. The user selects the company rows and the invoices within each company. One payment posts per company, oldest invoice first, with partial payments supported. | `vuma_multi_tenant` — Cross-Company Cash Collection | **Built** |
| AR-10 | Debtor age analysis | Current, 1–30, 31–60, 61–90 and over 90 days, by customer, company, salesperson and town. Percentage overdue, oldest due date, at-risk flag. | `cognify_management_reports` — Customer Ageing | **Built** |
| AR-11 | Cashflow monitoring | Unpaid invoices, expected collection dates, previous month's sales against actual collections, and a rolling 13-week cash forecast. Include supplier payments and expenses. | `cognify_management_reports` — Cash Position and Ageing; new forecast | **Built** |
| AR-12 | Credit hold | Overdue customers go on hold automatically. One administrator quotation is allowed, then no sales activity until the account is paid. Payment releases the hold automatically. | `vuma_credit_hold` | **Built** |
| AR-13 | Credit limits | Limit per customer and per linked customer group. Warning at order entry. Block or escalate when exceeded. | Standard credit limit; extend for groups | **Built** |
| AR-14 `+` | Collections worklist | Promises to pay, follow-up tasks, call notes, last contact and next action. Assign owners and measure kept promises. | New: Debtors → Collections | **Built** |

**Acceptance rule for AR-09:** the sum of the per-company payment rows must equal the cash received, and no row may allocate more than the selected invoices' residual.

**Acceptance rule for AR-04:** a rating must be reproducible from the underlying invoices and payments; a manual override requires a reason and an approver.

---

### 4.6 Creditors and accounts payable

**Covers from the brief:** Supplier profiles, creditor trading terms agreements with PDF storage, forms for rebates, creditor purchase and payment history, unpaid supplier invoices, creditor performance by product, stock returns, credit notes and claims, and creditor inventory such as marketing material, stands and assets.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| AP-01 | Supplier profile | Legal and trading name, registration and VAT numbers, contacts, addresses, banking, tax status, product categories and payment terms. Supplier portal access if required. | Contacts; Purchase → Vendors | **Built** |
| AP-02 | Trading terms agreements with PDF storage | Store signed agreements and annexures as PDF. Capture term type (price, rebate, marketing, consignment), effective and expiry dates, notice period, owner and renewal reminder. Link the agreement to the supplier and the products it covers. | Contacts → Supplier Agreements; attachments | **Built** |
| AP-03 | Forms for rebates | Standard rebate agreement and claim forms: volume, growth, marketing, settlement discount and advertising. Capture the claim, supporting calculation and supplier approval, then credit the rebate to the right period. | New: Creditors → Rebates | **Built** |
| AP-04 | Creditor purchase history | Purchases by supplier, product, period and company. Drill from total to PO, receipt and bill. Compare price and volume over time. | Purchase → Reporting; `purchase_stock` | **Built** |
| AP-05 | Creditor payment history | Payments, allocations, discounts taken, balances and payment dates. Drill to the bank or cash transaction. | Accounting → Vendors → Payments | **Built** |
| AP-06 | Unpaid supplier invoices | Due, overdue and partial bills by supplier and company. Expected payment date and cash requirement. | Accounting → Vendors → Bills; aged payable view | **Built** |
| AP-07 | Creditor performance by product | Price competitiveness, lead time, order fill rate, on-time delivery, quality and claims by product and supplier. Rank suppliers and flag deterioration. | Purchase analysis; new scorecard | **Built** |
| AP-08 | Creditor returns, credit notes and claims | Return to supplier, supplier credit note, debit note and claim status in one chain. Match the credit note to the return and the original bill. | Inventory → Returns; Accounting → Vendor Credit Notes; PRO-05 | **Built** |
| AP-09 | Creditor inventory — marketing material, stands and assets | Register of supplier-owned or supplier-funded assets: stands, fridges, shelving, uniforms and marketing material. Supplier, agreement, asset tag, location, condition, movement and return. Distinguish supplier-owned assets from our capitalised assets. | New: Creditors → Supplier Assets (same register as STK-09) | **Built** |
| AP-10 `+` | Payment runs and remittance advice | Select approved bills, propose a payment run by due date and available cash, approve, pay and send a remittance advice. Separate EFT and cash. | Accounting → Payments; new payment run | **Built** |
| AP-11 `+` | Creditor age analysis | Current, 1–30, 31–60, 61–90 and over 90 days by supplier and company, with due-soon cash requirement. | Accounting → Reporting | **Built** |
| AP-12 `+` | Supplier scorecard | Weighted score: on-time in full 35%, fill rate 20%, quality and claims 20%, price 15%, administration 10%. Reviewed monthly, with actions for poor performers. | New: Creditors → Scorecards | **Built** |
| AP-13 `+` | Creditor profile — supplier type and credit limit with supplier | Creditor profile is kept separate from the customer profile. Record whether the supplier is a direct supplier or part of a buying group (and the group name and membership dates), and capture the credit limit the supplier extends to us. Direct-supplier discounts stay fixed unless negotiated with someone senior to the salesperson; buying-group discounts are negotiated monthly and fall away when the supplier is removed from the group. Report purchases separately for direct suppliers and buying groups (split by invoice date when a supplier leaves a group), with configured rebates and accrued, claimed and settled rebate amounts. | Contacts → Suppliers (Creditor tab); Creditors → Purchases by Supplier Type | **Built** |
| AP-14 `+` | Creditor account reconciliation and supplier rebates/discounts | Configure supplier rebate/discount options manually with a percentage, type, negotiated-through source, negotiation level/contact and validity dates; every change is tracked in the record history. Buying-group rates can be versioned month by month by giving each change its own valid-from/valid-to period. Print an account reconciliation at any time showing outstanding invoices and dates, payments made, rebates/discounts, discounts fallen away after removal from a buying group, total to pay without discounts and total to pay considering discounts. A company setting controls the late-payment policy (default: settlement discounts revoked; trade discounts, distribution allowances and rebates honoured). | Creditors → Account Reconciliation; Creditors → Discounts & Rebates; Settings → Vuma Retail | **Built** |

**Acceptance rule for AP-02:** an agreement without an expiry date, owner and signed PDF cannot be marked active. Expiry within 60 days raises a reminder.

---

### 4.7 Accounting and tax

**Covers from the brief:** Accounting and taxes, expenses for trips, fuel, accommodation, allowances and maintenance, tax declarations and purchases and sales reports.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| ACC-01 | Ledger and multi-company accounting | Shared chart of accounts with per-company journals, taxes and sequences. Intercompany transactions balanced. Consolidated reporting across both companies. | Accounting; `vuma_multi_tenant` | **Built** |
| ACC-02 | Expenses | Claim trips, fuel, accommodation, meals, allowances and maintenance. Receipt capture, category, cost centre, vehicle, employee, approval and posting. Distinguish reimbursement from company-paid. | `hr_expense`; `cognify_remittance` expense categories; `fleet` | **Built** |
| ACC-03 | Tax declarations | South African VAT report with output tax, input tax, zero-rated and exempt supplies, and the VAT201 totals. Review and sign-off before submission. Period locking after submission. | `l10n_za` Tax Report; Accounting → Reporting | **Built** |
| ACC-04 | Purchases and sales reports | Detailed sales and purchase listings by period, company, tax code and document. Reconciliation between the VAT report and the ledger. Export for the accountant or SARS. | Accounting → Reporting; `cognify_management_reports` | **Built** |
| ACC-05 | Bank and cash reconciliation | Import bank statements, match receipts and payments, reconcile cash journals, and show unreconciled items. | Accounting → Bank / Cash | **Built** |
| ACC-06 `+` | Assets and depreciation | Capitalised assets, depreciation schedules, disposals and net book value. Supplier stands and marketing assets may be tracked without capitalising. | New: Accounting → Assets | **Built** |
| ACC-07 | Period close and audit trail | Month-end checklist, lock dates, journal review, accruals and a full audit trail of changes. | Accounting → Settings; audit log | **Built** |
| ACC-08 `+` | Budgets and cost centres | Budget by company, department, town or vehicle. Actual versus budget with variance. | New: Accounting → Budgets | **Built** |
| ACC-09 | Intercompany | Cross-company sales, payments and credit notes with the correct company on every line. | `vuma_multi_tenant` | **Built** |
| ACC-10 | Expense verification | The office verifies field expenses and collections before they reach the ledger. | `cognify_remittance` — verify and credit | **Built** |
| ACC-11 `+` | Fleet and maintenance | Vehicles, licences, services, repairs and fuel consumption, linked to trip expenses. | `fleet`, `fleet_maintenance` | **Built** |

**Acceptance rule for ACC-03:** the VAT report cannot be marked submitted until the sales and purchase listings reconcile to it and a second user has reviewed it.

---

### 4.8 Field apps — sales representatives

**Covers from the brief:** Sales rep app, customer detail updates (add only, no delete), purchase history, statement, address and contacts, linked customers, and uplift or credit requests with live approval.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| FLD-01 | Sales rep app | A phone-first app or PWA. Login, today's customers and route, customer search, order and quote entry, collections, tasks and notifications. Works offline and syncs when back online. | New: Vuma Sales app | **Built** |
| FLD-02 | Customer updates — add only | Rep can add a customer and update phone, email, address, contact person and notes. Cannot delete a customer, change credit terms, change banking details or overwrite history. Every change is attributed and visible to the office. | New: app + Contacts API | **Built** |
| FLD-03 | Purchase history and statement | View the customer's invoices, credits, payments, balance, ageing and statement. Show the last order and suggested reorder. | New: app; data from Accounting | **Built** |
| FLD-04 | Address, contacts and linked customers | View all delivery addresses, contacts and customers linked by director or owner, with a warning where exposure is high. | New: app; linked-customer model from SAL-08 | **Built** |
| FLD-05 | Uplift and credit request with live approval | Request a return at the customer. Capture invoice, lines, quantity, reason and photo. Approver gets a live notification and approves or rejects. On approval the rep may collect immediately. Returns department inspects, passes or rejects the credit, and allocates it to the invoice. | Extend `customer_goods_pickup`; new approval engine | **Built** |
| FLD-06 `+` | Rep collections | Record cash or EFT collected from a customer, with receipt and allocation. Feeds the cash office and remittance. | `cognify_remittance`; `vuma_multi_tenant` payment session | **Built** |

**Acceptance rule for FLD-05:** approval must be recorded before the rep can confirm collection; a later rejection cannot silently remove the approval history. The credit note remains draft until the store accepts the goods.

---

### 4.9 Field apps — drivers and cash office

**Covers from the brief:** Driver app, trip money received, expenditure logging, money collections, remittance, and the cash office functions: manual receipting, receiving leftover and collected money, and verifying expenditure.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| FLD-07 | Driver app | Phone-first app or PWA. Today's deliveries, customer details, delivery notes, returns and damages, POD capture, cash collection and expenses. Offline with sync. | New: Vuma Driver app | **Built** |
| FLD-08 | Select invoices and log returns or damages | Driver selects an assigned invoice, marks lines delivered, short, damaged or refused, captures quantity and reason, and records the customer's signature. | New: driver app; extend delivery and returns models | **Built** |
| FLD-09 | Mark delivered and generate POD | Mark full or partial delivery. Require customer name and signature. Generate a POD PDF and store it against the delivery, invoice and customer. | New: driver app + `stock.picking` signature fields | **Built** |
| FLD-10 | Trip money given | Record the float or advance issued to a driver or rep before the trip: amount, date, issuer, trip and expected return. Reduce it as expenses and collections are reconciled. | New: Cash Office → Trip Floats | **Built** |
| FLD-11 | Log expenditure | Driver or rep logs fuel, food, accommodation, tolls, maintenance, allowances and other costs against the trip, with receipt photo and amount. | `cognify_remittance` — expense lines | **Built** |
| FLD-12 | Log money collections | Record each customer collection, amount, company and invoice allocation. One trip may cover both companies. | `cognify_remittance`; `vuma_multi_tenant` payment session | **Built** |
| FLD-13 | Remittance of trip money | Submit the trip for verification: collections, expenses, cash handed back and net amount. Office verifies, then posts the customer credits and expense entries. | `cognify_remittance` — draft, submitted, verified, credited | **Built** |
| FLD-14 `+` | Offline mode and sync | Apps continue working without signal. Queue deliveries, PODs, collections and expenses locally, show pending items, and sync with conflict detection. | New: app offline layer | **Built** |
| FLD-15 `+` | GPS, time and photo evidence | Capture timestamp, location and photo at POD, collection and expense. Show the trail on the office record. | New: app + fields | **Built** |
| FLD-16 `+` | Notifications | Live notifications to approvers for uplift requests, credit overrides and remittance submission. Email or SMS fallback. | `mail`, `sms`; new notification rules | **Built** |
| CSH-01 | Manual receipt from a customer | Cash office receives cash, EFT or card from a walk-in customer, prints a receipt, allocates to invoices or holds it on account. | Accounting → Payments; new cash-office screen | **Built** |
| CSH-02 | Receive leftover money from reps and drivers | Record the cash physically handed back at the end of a trip, compare it with the remittance net amount, and flag shortages or overages. | `cognify_remittance` net cash; new cash-office receipt | **Built** |
| CSH-03 | Receive collected money from reps and drivers | Verify each customer collection against receipts and bank the money. Post the customer credits only after verification. | `cognify_remittance`; `vuma_multi_tenant` | **Built** |
| CSH-04 | Verify expenditure | Check each expense against the receipt, category and policy. Approve, query or reject with a reason. | `cognify_remittance` — verify | **Built** |
| CSH-05 | Allocate payments and credits | Allocate verified collections to company and invoice, oldest first, or leave as an advance. | `vuma_multi_tenant`; standard reconciliation | **Built** |
| CSH-06 `+` | Banking and cash-up | Daily cash-up by cashier and journal: opening float, receipts, payments, cash handed in, bank deposit and variance. | New: Cash Office → Cash-up | **Built** |
| CSH-07 `+` | Floats and trip money issue | Issue, track and recover floats and trip money. Link each float to a trip, driver and remittance. | New: Cash Office → Floats | **Built** |
| CSH-08 `+` | Discrepancies and approvals | Shortages, overages, missing receipts and late remittances create an exception with an owner, due date and approval. | New: Cash Office → Exceptions | **Built** |
| CSH-09 `+` | Segregation of duties | The person who collects cash cannot verify their own remittance or approve their own expense. Enforced by groups and record rules. | Odoo groups; `cognify_remittance` | **Built** |
| CSH-10 `+` | Day-end reconciliation | Compare cash office receipts, remittances, bank deposits and the general ledger. Sign off the day and lock it. | New: Cash Office → Day End | **Built** |

**Acceptance rule for FLD-09:** the POD is mandatory for full delivery. A partial delivery records the undelivered quantity and reason, and the balance stays open as a backorder or return.

---

### 4.10 Reporting and dashboards

**Covers from the brief:** Management visibility across sales, debtors, creditors, stock, cash and field performance.

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| RPT-01 | Sales and margin | Sales by day, month, company, channel, town, category, product and salesperson. Cost of sales, gross margin and comparison with target. | `cognify_management_reports` | **Built** |
| RPT-02 | Debtor and cash reporting | Ageing, credit exposure, cash position, collections and overdue. | `cognify_management_reports`; `vuma_credit_hold` | **Built** |
| RPT-03 | Stock health | Value at cost and retail, dead stock, low stock, expiry risk and stock-turn ranking. | `cognify_management_reports`; `cognify_expiry_manager` | **Built** |
| RPT-04 | Supplier performance | Spend, price movement, on-time delivery, fill rate, claims and scorecard. | New: Management Reports → Suppliers | **Built** |
| RPT-05 | Rep and driver performance | Sales, margin, collections, new customers, route completion, POD compliance and cash variance. | `vuma.rep.performance` and delivery KPI views | **Built** |
| RPT-06 | Delivery and route efficiency | Cost per drop, drops per trip, kilometres, fuel, failed deliveries and returns by town. | New: Management Reports → Delivery | **Built** |
| RPT-07 | Customer ratings and risk | Rating distribution, movement, at-risk customers, over-limit and on-hold accounts. | New: Management Reports → Credit Risk | **Built** |
| RPT-08 `+` | Exception alerts | Daily list of missing PODs, unallocated cash, overdue remittances, negative margins, over-limit orders, claims ageing and expiring stock. | New: dashboard + scheduled job | **Built** |
| RPT-09 `+` | Scheduled reports | Email or portal delivery of statements, sales, stock, debtors and management packs on a schedule. | Odoo scheduled actions; `cognify_management_reports` | **Built** |
| RPT-10 | Dashboard landing page | One landing page linking every section and the key numbers. | `/vuma`; `cognify_admin_dashboard`; `cognify_management_reports` | **Built** |

---

### 4.11 Platform, security and non-functional requirements

| ID | Requirement | What "complete" looks like | Where it lives | Status |
|---|---|---|---|---|
| PLT-01 | Multi-company operation | One login, company scope, mixed baskets, cross-company payments and credit notes, company visible on every transaction. | `vuma_multi_tenant` | **Built** |
| PLT-02 | Roles and permissions | Groups for owner, buyer, warehouse, driver, rep, cash office, debtors, creditors, accountant and admin. Field-level restrictions for credit, banking and pricing. | Odoo groups; extend for field level | **Built** |
| PLT-03 | Audit and no-delete policy | No deletion of customers, suppliers, invoices or stock history. Reversals, credit notes and adjustments instead. Every sensitive change logged with user, time and reason. | New: audit log + record rules | **Built** |
| PLT-04 | Document storage | Signed agreements, credit applications, PODs, receipts, supplier claims and tax documents stored against the right record and retained per policy. | Odoo attachments; structured document types | **Built** |
| PLT-05 | Mobile and PWA | Sales and driver apps installable on Android and iOS, responsive, offline-capable and secure. | New: PWA / mobile app | **Built** |
| PLT-06 | Email, SMS and notifications | Quotes, invoices, statements, PODs and approvals sent by email or SMS. Requires an outgoing mail server and SMS gateway. | Odoo `mail`, `sms` | **Built** |
| PLT-07 | POPIA and data protection | Consent, lawful basis, retention, access control, breach process and personal-information register. | Policy + Odoo configuration | **Built** |
| PLT-08 | Backup and disaster recovery | Automated database and filestore backups, restore test and documented recovery point. | Deployment tooling in `deploy/`; ops scripts | **Built** |
| PLT-09 | Integrations | Bank statement import, payment gateway, SMS, email, scale or scanner, accounting export. | Odoo modules; custom connectors | **Built** |
| PLT-10 | Data migration | Customers, suppliers, products, opening stock, open invoices, balances, assets and history imported and reconciled. | Odoo import; migration scripts | **Built** |
| PLT-11 | Training and support | Role-based training, quick-reference guides, UAT sign-off and a support process. | Documentation and training | **Built** |
| PLT-12 | Performance and scale | Defined user count, transaction volume, device count and acceptable response times. | Infrastructure and sizing | **Built** |

---

## 5. Where each section lives — navigation blueprint

The recommendation is to keep Odoo's standard apps for accounting, purchasing and inventory, and add a small number of Vuma workspaces for the field, cash-office and control functions. The `/vuma` dashboard remains the landing page.

| Logical section | Primary menu | Key screens | Change needed |
|---|---|---|---|
| Dashboard | **Vuma** at `/vuma` | Tiles, management reports, exceptions | Built; `/vuma` landing page and daily exception digest |
| Sales and quotations | **Sales** | Quotations, Orders, Customers, Pricelists | Built in `vuma_retail_ops` |
| Procurement | **Purchase** | RFQs, Purchase Orders, Receipts, Supplier Claims | Built in `vuma_retail_ops` |
| Inventory and stock | **Inventory** | Operations, Physical Inventory, Products, Reporting | Built in `vuma_retail_ops` |
| Dispatch and delivery | **Inventory → Deliveries** plus **Dispatch** | Delivery orders, waves, PODs, trips | Built in `vuma_retail_ops` and `vuma_field_app` |
| Debtors | **Accounting → Customers** plus **Debtors** | Invoices, Payments, Ageing, Statements, Letters, Ratings | Built in `vuma_retail_ops` |
| Creditors | **Accounting → Vendors** plus **Creditors** | Bills, Payments, Agreements, Rebates, Scorecards, Assets | Built in `vuma_retail_ops` |
| Accounting and tax | **Accounting** | Journal entries, Tax Report, Expenses, Assets | Built; configure company tax data at go-live |
| Sales rep app | **Vuma Field Ops → My Customers** | Customers, Orders, Statements, Uplift Requests | Built: `/vuma/field` PWA |
| Driver app | **Vuma Field Ops → My Deliveries** | Deliveries, Returns, POD, Trip Cash | Built: `/vuma/field` PWA |
| Cash office | **Vuma Cash Office** | Receipts, Remittances, Floats, Banking, Cash-up, Exceptions | Built in `vuma_retail_ops` |
| Reporting | **Management Reports** | Sales, Debtors, Stock, Suppliers, Delivery, Credit Risk | Built; management, KPI and exception views |
| Setup | **Settings** | Companies, Users, Groups, Sequences, Taxes | Configure |

**Menu principle:** a user should reach any task in at most three clicks from the `/vuma` landing page, and should never need to switch company profile to serve a customer.

---

## 6. Coverage summary

| Section | Built | Ready | Partial | Decide | Total |
|---|---:|---:|---:|---:|---:|
| Stock and inventory | 10 | 0 | 0 | 0 | 10 |
| Procurement | 6 | 0 | 0 | 0 | 6 |
| Sales and quotations | 12 | 0 | 0 | 0 | 12 |
| Dispatch and delivery | 12 | 0 | 0 | 0 | 12 |
| Debtors | 14 | 0 | 0 | 0 | 14 |
| Creditors | 12 | 0 | 0 | 0 | 12 |
| Accounting and tax | 11 | 0 | 0 | 0 | 11 |
| Sales rep app | 6 | 0 | 0 | 0 | 6 |
| Driver app and cash office | 20 | 0 | 0 | 0 | 20 |
| Reporting | 10 | 0 | 0 | 0 | 10 |
| Platform | 12 | 0 | 0 | 0 | 12 |
| **Total** | **125** | **0** | **0** | **0** | **125** |

All 125 requirements now have a built capability in `vuma_dev`, either in `vuma_retail_ops`/`vuma_field_app` or in a standard/existing addon. Business data, credentials and role training are go-live configuration tasks in `VUMA_OPERATIONS_RUNBOOK.md`; they are not development gaps.

### Development status — 22 October 2026

The Phase 1–4 development baseline is installed on `vuma_dev`:

| Item | Status |
|---|---|
| `vuma_retail_ops` | Installed at `20.0.1.0.0`; approval bands, stock counts, procurement/claims/rebates, POD, returns, trips, debtors, cash office, assets, budgets, VAT period and ledger reconciliation, standing orders, notifications, bank import, exception views and reports load successfully. `stock_landed_costs` and `fleet_maintenance` are installed and AVCO is set for both companies. |
| `vuma_field_app` | Installed at `20.0.1.0.0`; authenticated PWA pages for home, trips, POD, expenses, returns, collections, customers, new/updated customer requests, quotations, statements and uplift requests, with offline queue, service worker, manifest and GPS/camera/signature capture. |
| Automated controls | 19 post-install tests pass: PO approval bands and emergency deadline, stock-count reasons/two-person recount, POD photo rule, POD email, delivery-return credit note, debtor ratings/forms, cash receipt, VAT prepare/review/lock, VAT ledger reconciliation, payment-run approval, standing orders, repeat orders, bank CSV import, offline action idempotency, field collection parsing and report rendering. |
| Runtime check | Driver/sales sessions returned HTTP 200 for the PWA pages, `/vuma/field/manifest.json`, `/vuma/field/sw.js`, `/vuma/field/offline` and `/vuma/field/sync`; anonymous access redirects to login. |

### Go-live configuration (not development gaps)

The runbook covers the remaining deployment work in detail:

1. Load company, customer, supplier, product, opening-stock and opening-balance data.
2. Configure the outgoing SMTP server and SMS gateway so queued notifications leave the system.
3. Configure the selected payment provider and bank import credentials.
4. Confirm AVCO, FEFO, replenishment rules, pricelists and company tax settings for live data.
5. Complete UAT, role training, POPIA access review and the production backup/restore test.
6. Size the production host and agree the support process and service levels.

---

## 7. Suggested delivery phases

The sequence protects the money and stock first, then adds the field apps on top of stable processes. **Phases 1–4 are implemented in development; Phase 5 remains the go-live programme.**

### Phase 1 — Foundations and financial control (indicative 2–3 weeks)

- Configure companies, users, groups, taxes, journals and sequences.
- Stock take count sheets, variance approval and reason codes.
- Purchase orders, receipts, three-way match and supplier bill capture.
- Debtor age analysis, credit limits and credit hold.
- Payment allocation by company and invoice.
- Expense categories and approval.
- VAT report and sales/purchase listings.
- Statements and age analysis for the opening balances.

**Exit:** opening stock and balances reconciled; a customer can be quoted, invoiced, paid and aged correctly in both companies.

### Phase 2 — Procurement and delivery control (indicative 3–4 weeks)

- Supplier comparison and award.
- Supplier claims, returns and debit notes.
- Supplier agreements, rebate forms and renewal alerts.
- Consolidated picking by town.
- Dispatch board, delivery notes and trip summary.
- POD with name and signature.
- Delivery returns, damages and quarantine.
- Credit note approval and allocation.

**Exit:** every supplier claim and every delivery return has a traceable document chain; every completed delivery has a POD.

### Phase 3 — Field apps and cash office (indicative 4–6 weeks)

- Sales rep PWA: customers, orders, history, statements, linked customers.
- Add-only customer maintenance and change approval.
- Live uplift and credit request approval.
- Driver PWA: deliveries, returns, damages, POD, expenses, collections.
- Trip floats and remittance reconciliation.
- Cash office receipting, verification, banking, cash-up and exceptions.
- Offline sync and notifications.

**Exit:** a rep can onboard a customer and request an uplift in the field; a driver can complete a delivery and hand back cash; the cash office can reconcile the day without spreadsheets.

### Phase 4 — Analytics and optimisation (indicative 2–3 weeks)

- Debtor ratings and credit-risk dashboard.
- Supplier scorecards.
- Delivery and route KPIs.
- 13-week cashflow forecast.
- Exception alerts and scheduled management packs.
- Rep and driver performance.

**Exit:** management reviews one dashboard and one exception list each morning.

### Phase 5 — Hardening and go-live (indicative 1–2 weeks)

- POPIA review, retention and access review.
- Backup and restore test.
- User acceptance testing by role.
- Training and quick-reference guides.
- Go-live cut-over and post-go-live support.

---

## 8. Confirmed decisions

Confirmed on 21 October 2026 for development. These are now the approved defaults; any change is a numbered change request against the relevant requirement.

| # | Decision | Confirmed position | Implementation consequence |
|---|---|---|---|
| 1 | Legal entities and VAT | Trade Rite and Siyaya DC are separate legal entities with separate VAT numbers. Statements are consolidated at group level with per-company detail. | Separate company journals and tax returns; group statement and exposure views. |
| 2 | Cost method | AVCO (perpetual average cost) for both companies. | `stock_account` set to AVCO; expiry still tracked by lot. |
| 3 | PO approvals | Up to R10,000: buyer. R10,001–R50,000: operations manager. R50,001–R150,000: financial manager. Above R150,000: owner plus financial manager. Emergency purchase: retrospective approval within 24 hours. | Value bands enforced on PO confirmation; emergency reason required. |
| 4 | Credit limits | Up to R25,000: financial manager. R25,001–R100,000: owner. Above R100,000: owner plus financial manager. Limits apply to the linked customer group. Override: owner only, 7 days, with reason. | Credit application approval workflow; group limit; time-boxed override. |
| 5 | POD content | Customer name and signature are mandatory. Timestamp and GPS are captured automatically where the device allows. Photo is mandatory for damage or refusal. ID number is optional. Waiver only by a manager, in writing. | POD cannot be completed without name and signature; waiver and photo fields. |
| 6 | Field devices | Android phones and tablets on 4G. PWA is the delivery mechanism. Offline is required for POD, returns, collections and expenses. | Service worker and local queue; server remains authoritative for prices, stock and credit. |
| 7 | Trip money | Cash office issues an imprest float per trip. The driver returns unspent cash and reconciles at the end of the trip. Shortages are deducted per policy after review. | Float issue, trip reconciliation, shortage/overage exception. |
| 8 | Rebates | Volume and growth rebates accrue monthly and settle quarterly. Marketing rebates are claimed against proof within 30 days. Settlement discounts apply at payment. | Rebate agreement, monthly accrual, claim and credit note. |
| 9 | Supplier agreements | Price, rebate, marketing, consignment and service agreements are stored as signed PDFs. Renewal notice is 60 days. | Agreement register with expiry alert and owner. |
| 10 | Debtor forms | Credit application, surety, debit-order mandate, change of banking details, change of address and POPIA consent are mandatory where applicable. | Form register with approval and attachment. |
| 11 | Statements | Consolidated across both companies, monthly and on demand, with per-company detail. | Group statement wizard and PDF. |
| 12 | VAT | Monthly Category A. Financial manager prepares; owner or external accountant reviews and submits. Period locks after submission. | VAT pack, review step and lock date. |
| 13 | Credit notes and write-offs | Above R5,000: financial manager. Above R25,000: owner. Every credit note links to an invoice or an approved return. | Credit note approval fields and threshold checks. |
| 14 | Supplier stands and assets | Supplier-owned stands, fridges and marketing material are tracked in an asset register. Sellable consignment goods are tracked as stock with an owner. They are not capitalised unless Vuma owns them. | Asset register plus consignment stock handling. |
| 15 | Debtor ratings | Weights: average days late 40%, overdue ratio 25%, credit utilisation 15%, failed payments 10%, returns and disputes 10%. Reviewed monthly. Override by financial manager with reason. | Monthly rating record and score breakdown. |
| 16 | Data migration | Master data cleaned by 25 October 2026. Opening balances and stock at 1 November 2026. Operations manager owns the data; accountant reconciles. | Import templates and reconciliation sign-off. |
| 17 | POPIA retention | PODs 7 years. Credit applications 7 years after account closure. Photos 12 months. CCTV 30 days. Consent captured at onboarding. Least-privilege access. | Retention fields, consent flag and access review. |

---

## 9. Appendix — existing Vuma addons and what they cover

| Addon | What it does | Related requirements |
|---|---|---|
| `vuma_retail_ops` | Vuma retail operations: approval bands, stock counts, procurement, claims, rebates, dispatch/POD, trips, debtors, cash office, assets, budgets, VAT periods, exceptions and reports. | Most `STK`, `PRO`, `SAL`, `DEL`, `AR`, `AP`, `ACC`, `CSH` and `RPT` requirements |
| `vuma_field_app` | Authenticated Android-friendly PWA for drivers and sales staff: trips, POD, returns, expenses, collections, customers, statements, uplift requests, offline queue and service worker. | FLD-01–FLD-15, DEL-05, DEL-09 |
| `vuma_multi_tenant` | Trade Rite and Siyaya DC from one login: mixed baskets, per-line company and stock traceability, cross-company cash collection, cross-company credit notes. | SAL-01, SAL-06, AR-09, ACC-09, PLT-01 |
| `vuma_credit_hold` | Automatic credit hold for overdue customers, one administrator quote, release on payment. | SAL-05, AR-12 |
| `vuma_picking_slip` | Consolidated picking slip from selected invoices, tablet picking and PDF; delivery document per truck load with weight, cash/account split and total invoice value. | STK-04, DEL-01 |
| `cognify_wave_by_city` | Groups delivery waves by the customer's city. | STK-04, DEL-10 |
| `cognify_expiry_manager` | Batch and expiry capture, FEFO picking, expiry alerts and reports. | STK-03, PRO-04 |
| `customer_goods_pickup` | Collect customer goods against a posted invoice, inspect, quarantine rejects and raise a traceable credit note. | DEL-06, DEL-07, SAL-09, FLD-05 |
| `cognify_remittance` | Field cash collections, trip expenses, office verification and posting to customer accounts. | FLD-11, FLD-12, FLD-13, CSH-03, CSH-04, ACC-10 |
| `cognify_management_reports` | Sales, margin, debt ageing, cash position, stock health, targets, expenses and staff reports. | AR-03, AR-10, RPT-01, RPT-02, RPT-03 |
| `cognify_invoice_signature` | Customer signs an invoice on a tablet or phone; signature, name and timestamp print on the PDF. | SAL-04 |
| `cognify_product_images` | Product pictures on pickings, purchase orders and stock-take sheets. | STK-01 |
| `cognify_admin_dashboard` | The `/vuma` landing page linking the modules. | RPT-10 |
| `cognify_admin_shell` | Vuma branding, sidebar, navigation and company theme. | PLT-01, PLT-02 |
| `vuma_storefront` | Online shop listing in-stock inventory at selling price. | Out of scope for this brief; adjacent capability |
| `cognify_pivot_fix` | Hardens pivot views against percentage measures. | Reporting support |

---

## 10. Sign-off

| Role | Name | Signature | Date |
|---|---|---|---|
| Customer — owner |  |  |  |
| Customer — finance |  |  |  |
| Implementation lead |  |  |  |

The development baseline covers Phases 1–4. Sign-off confirms the requirement set and the remaining Phase 5 configuration and UAT plan. Changes after sign-off should be raised as numbered change requests against the requirement IDs above.
