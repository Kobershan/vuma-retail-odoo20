# Vuma Retail — Operations, Go-Live and Support Runbook

**Version:** 1.0  
**Date:** 22 October 2026  
**Applies to:** `vuma_dev` and the production `vuma_retail` deployment

---

## 1. What is already configured

| Area | Configuration |
|---|---|
| Companies | Trade Rite and Siyaya DC remain separate legal entities and VAT numbers. Group reporting and mixed baskets use `vuma_multi_tenant`. |
| Inventory valuation | All product categories are set to **AVCO** for both companies by the module post-init hook. The confirmed opening-stock date is 1 November 2026. |
| Standard inventory | Lots/expiry (`cognify_expiry_manager`), barcodes, internal transfers, replenishment, landed costs (`stock_landed_costs`) and FEFO are installed. |
| Sales | Quotations, pricelists, payment/delivery terms, backorders, portal signature, invoice signature and consolidated invoicing are available. |
| Procurement | RFQ comparison, value-based PO approval, receiving, supplier claims, returns, agreements, rebates, payment runs and aged payables are available. |
| Field app | Drivers and sales reps use the authenticated PWA at `/vuma/field`. |
| Cash office | Receipts, floats, cash-up, trip reconciliation, exceptions, bank statement CSV import and bank reconciliation are available. |
| Accounting | VAT periods with prepare/review/submit/lock, VAT ledger reconciliation, budgets, fixed assets, fleet maintenance and exception digest are available. |
| Retention | POPIA consent is captured on the debtor form. Optional POD/return photos are purged after 12 months by a monthly cron; POD signatures and financial documents remain for seven years. Change the period with the system parameter `vuma.retention.photo_months`. |

### Confirmed cost method check

The post-init hook in `vuma_retail_ops` sets `property_cost_method = average` for every product category in every company. If a new category is added later, set its cost method to AVCO before using it.

---

## 2. Go-live configuration checklist

Complete these items once per company. They are configuration rather than code.

### Company and accounting
- [ ] Confirm legal name, registration, VAT number, address, bank details and logo for each company.
- [ ] Confirm the chart of accounts, journals, taxes and sequences.
- [ ] Confirm monthly VAT Category A periods and the tax lock date.
- [ ] Set opening balances and stock at 1 November 2026 and reconcile to the trial balance.
- [ ] Give the external accountant a dedicated finance user and review access quarterly.

### Stock
- [ ] Confirm warehouses, stock locations and quarantine location.
- [ ] Confirm lot/expiry and FEFO settings for products that expire.
- [ ] Set min/max reorder rules and review suggested replenishment weekly.
- [ ] Confirm barcode labels for products, locations and pallets.
- [ ] Load opening stock by lot and reconcile the valuation report.

### Sales and debtors
- [ ] Load customer master data, credit limits, linked customer groups and POPIA consent forms.
- [ ] Confirm pricelists, promotional date ranges and price-override permissions.
- [ ] Confirm payment terms and delivery terms.
- [ ] Confirm standing orders and run one test generation.
- [ ] Confirm credit-hold rules and one-administrator-quotation behaviour.
- [ ] Test a consolidated statement and the monthly statement email.

### Procurement and creditors
- [ ] Load supplier master data, banking details and signed agreements.
- [ ] Mark each supplier as a Direct Supplier or Buying Group (and capture the group name and membership dates) and capture the credit limit the supplier extends to us.
- [ ] Confirm PO approval bands and emergency purchase process.
- [ ] Load rebate agreements and confirm quarterly claim dates.
- [ ] Load supplier rebate/discount options with percentages, negotiated-through source, negotiation level/contact and validity dates; confirm the late-payment discount policy in Settings → Vuma Retail.
- [ ] For buying groups, capture each monthly rate as its own valid-from/valid-to option; when a supplier is removed from the group, record the removal date or use Remove From Buying Group so group discounts fall away.
- [ ] Print a test creditor account reconciliation and purchases-by-supplier-type report.
- [ ] Test supplier claim, debit note and payment run.
- [ ] Confirm remittance advice recipients.

### Field and cash office
- [ ] Issue Android devices, install the PWA, enable GPS and camera permissions.
- [ ] Test offline POD, return, expense and collection on a real device; reconnect and confirm sync.
- [ ] Confirm float limits and shortage policy.
- [ ] Test cash-up, bank import and day-end sign-off.
- [ ] Confirm the manager-only POD waiver process.

### Readiness
- [ ] Run the backup and restore test in section 5.
- [ ] Complete UAT by role in section 6.
- [ ] Deliver role training and collect signed attendance.
- [ ] Agree the support process in section 7.
- [ ] Obtain written customer sign-off on `VUMA_RETAIL_REQUIREMENTS.md`.

---

## 3. Messaging and integrations

The notification layer writes every approval/remittance event to the record chatter immediately. It also queues email when a recipient has an email address. SMS is queued through the Odoo SMS framework when an SMS gateway/credit is configured.

### Email
1. Configure **Settings → Technical → Outgoing Mail Servers** with the production SMTP account.
2. Set a valid `email_from` on each company.
3. Run **Settings → Technical → Email → Send Test Email**.
4. Check `mail.mail` records move from `Outgoing` to `Sent`.

### SMS
1. Install/confirm the `sms` module and the selected SMS provider.
2. Configure the provider credentials and sender ID.
3. Send a test to an approved South African number.

### Bank import
Use **Accounting → Vuma Accounting → Import Bank Statement**. The CSV must contain a header row with at least `date` and `amount`; optional columns are `reference`, `partner` and `description`. Imported lines are unreconciled statement lines. Complete matching in the standard bank reconciliation screen.

### Payment gateway and accounting export
Payment providers are configured under **Accounting → Configuration → Payment Providers** using the chosen South African provider. The VAT ledger wizard and standard list export provide the accountant/SARS extract. Provider credentials and merchant onboarding are external dependencies.

### Scale and scanner
Barcode scanning uses the device camera or a Bluetooth/USB scanner that presents itself as a keyboard. Test the scanner on the receiving, count and dispatch screens before go-live.

---

## 4. POPIA and access control

- Consent is captured through the **POPIA Consent** debtor form and stored against the customer.
- Photos are cleared after 12 months by the monthly `POPIA photo retention` cron.
- POD signatures, invoices, credit applications and statements are retained for seven years; do not delete completed business documents.
- Access is least-privilege through the Vuma groups. Review users quarterly:
  - Owner
  - Operations manager
  - Financial manager
  - Debtors clerk
  - Creditors clerk
  - Cashier
  - Sales representative
  - Driver
- The audit log records sensitive state and approval changes. Do not delete audit records.
- Report a suspected data breach to the Information Officer immediately; preserve logs and follow the POPIA breach process.

---

## 5. Backup and disaster recovery

The deployment scripts are in `deploy/`:

- `deploy/export-vuma.sh` — custom-format database dump plus filestore archive, with SHA-256 manifest.
- `deploy/restore-vuma.sh` — verified restore with `--force` protection.

### Backup schedule

- Database + filestore: nightly at 01:00.
- Off-site copy: after every nightly backup.
- Retention: 14 daily, 8 weekly, 12 monthly.
- Store backups encrypted and restrict access to the operations manager and implementation lead.

### Restore test — completed 22 October 2026

The development database was dumped and restored into a separate database:

```bash
export PGPASSWORD='…'
pg_dump -h localhost -U odoo -d vuma_dev --no-owner --no-privileges \
  --format=custom --file=/tmp/vuma_dev_backup.dump
createdb -h localhost -U odoo -O odoo vuma_restore_test
pg_restore -h localhost -U odoo -d vuma_restore_test --no-owner \
  --no-privileges --exit-on-error /tmp/vuma_dev_backup.dump
psql -h localhost -U odoo -d vuma_restore_test -Atc \
  "select name,state from ir_module_module where name like 'vuma_%';"
```

Result: restore completed; `vuma_retail_ops` and `vuma_field_app` were both `installed`. The filestore archive was created and its tar index verified. Production must repeat this test on the actual backup volume before go-live.

Recovery point objective: 24 hours. Recovery time objective: 4 hours for a full restore on the production host.

---

## 6. UAT and training by role

### Owner
- Approve a PO above R150,000 with the financial manager (two different users).
- Approve/reject a credit limit above R100,000.
- Approve a credit note above R25,000.
- Review the daily exception digest and monthly management pack.

### Operations manager
- Approve a PO between R10,001 and R50,000.
- Approve a supplier claim and an uplift request.
- Review stock count variances and approve a recount.
- Dispatch a trip and review POD compliance.

### Financial manager
- Prepare, review and submit a VAT period; confirm the lock date.
- Approve a payment run and release EFT.
- Review a debtor rating override and a credit note between R5,001 and R25,000.
- Reconcile the VAT ledger to the VAT period and export the pack.

### Debtors clerk
- Capture a credit application with the signed attachment.
- Run a consolidated statement on demand and by cron.
- Allocate a cross-company collection.
- Work a promise-to-pay task and record the outcome.

### Creditors clerk
- Compare RFQs, record the award reason and raise a PO.
- Capture a supplier claim with evidence.
- Generate a quarterly rebate claim and payment run.

### Cashier
- Issue a trip float and receive the returned cash.
- Verify a remittance and a trip expense.
- Close a cash-up and investigate a shortage.
- Import a bank statement and reconcile.

### Driver
- Open today's trip, complete a full POD, a partial POD and a refused delivery with a photo.
- Log a return and an expense offline, then sync.
- Record a collection and hand back the cash.

### Sales representative
- Search for a customer, create a quotation from the field app, request an uplift and submit a customer update.
- View a statement and linked customers.

**UAT exit:** every scenario signed off by the process owner, no Severity 1 or 2 defects open, and offline sync verified on at least two physical Android devices.

---

## 7. Support process

| Severity | Definition | First response | Target resolution |
|---|---|---|---|
| S1 | Production down, data loss or security incident | 30 minutes | Workaround or restore within 4 hours |
| S2 | A critical business process is blocked | 2 business hours | 1 business day |
| S3 | A user or report is impaired with a workaround | 1 business day | 5 business days |
| S4 | Request, cosmetic issue or enhancement | 2 business days | Next release |

Channels: support email and a named WhatsApp/phone escalation contact. Every ticket records the user, company, requirement ID, steps, screenshots and device. Changes to approved scope become numbered change requests against `VUMA_RETAIL_REQUIREMENTS.md`.

---

## 8. Sizing and performance assumptions

- Concurrent named users: up to 40 internal users plus 30 field devices.
- Peak transactions: 200 invoices/day, 100 deliveries/day, 50 stock movements/day.
- Field devices: Android 10+ phones/tablets, Chrome, 4G, camera and GPS.
- Server: 8 vCPU, 16 GB RAM, SSD, separate database and filestore backups. Increase to 12 vCPU / 32 GB if concurrent users exceed 60 or PDF generation is frequent.
- Odoo workers: 8 HTTP workers plus cron workers; limit cron concurrency to 2 during month-end.
- Response target: page load under 2 seconds on the LAN, under 5 seconds on 4G for field pages.
- PDF generation: statements and management packs should run outside business peak hours.

Revisit sizing after the first month of production statistics.
