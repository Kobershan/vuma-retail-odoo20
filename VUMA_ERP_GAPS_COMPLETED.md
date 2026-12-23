# Vuma Retail — ERP gap completion addons

Seven addons were added under `custom-addons/` to close the gaps identified in
the ERP review. They follow the existing Vuma conventions (access groups,
audit log mixin, chatter, sequence files, Odoo 20 `<list>` views) and do not
modify existing addons.

| Addon | Menus | Main capabilities |
|---|---|---|
| `vuma_workforce` | Workforce | Employment contracts, payroll periods, payslips with SA PAYE/UIF/SDL, GL posting and payment, sales commission rules/lines pulled into payslips, employee/driver compliance documents with expiry alerts, training records, shift rosters, onboarding/performance/disciplinary records |
| `vuma_quality_compliance` | Quality & Compliance | QC templates/inspections, lot QC state and blocking of held/rejected lots in deliveries, NCR/CAPA workflow, product/lot recalls with affected-delivery tracing, cold-chain devices and temperature excursion logs, supplier compliance document register with expiry alerts, customs declarations, product compliance fields |
| `vuma_service_ops` | Service & Assets | Service tickets with SLA tracking, customer asset register with warranty and recovery, service/repair jobs with labour and parts cost, RMA workflow through inspection to credit note |
| `vuma_planning_ops` | Planning & Warehouse | History-based demand forecast, replenishment run (purchase orders and source-to-destination warehouse/store transfers), repack/bulk-break orders through the production virtual location, stock ageing SQL report, bin slotting and directed putaway, pallet control on packages, route stop optimisation, fleet cost and compliance/expiry register |
| `vuma_finance_ops` | Finance Close & Treasury | Accruals/prepayments/deferred income with monthly schedules, intercompany recharge invoices/bills, group consolidation with intercompany eliminations, bank coding rules during CSV bank import, month-end close checklist, fixed asset tax wear-and-tear/impairment/disposal, budget variance alert report, automated dunning rules, payment plans, treasury facilities, FX exposure and GRNI reports |
| `vuma_commercial_ops` | Commercial & Growth | Customer rebate agreements and claims converted to credit notes, marketing campaigns with lead/order attribution and ROI, customer segment and consent fields, Odoo loyalty/gift-card modules, B2B portal reorder from invoice/order and credit summary page |
| `vuma_platform_ops` | Platform & Governance | Webhook endpoints and HMAC-signed delivery log with retries/dead-letter, AP document intake to draft supplier bill, mobile device registry with push queue and remote-wipe flag, POPIA privacy requests with export/anonymisation and processing-activity register, data-quality duplicate scan, partner merge request/approval, approval delegation register, MFA/security audit, health alerts |
| `vuma_data_governance` | Data Governance | Regime register (POPIA, FICA/FAIS, HPCSA/NHA, SAHPRA/GxP, Retail/CPA/Tax/PCI), data categories, company compliance profiles, storage rules (retention, action, encryption, access, residency, immutability, backups), strictest-rule resolution with company overrides only able to strengthen, legal holds, retention scan/approval/disposal runs with evidence CSV, storage control audit against company encryption/region/backup settings, and seeded SA starter rules in draft pending legal sign-off |

## Configuration after install

- Payroll: configure the payroll expense, payable, PAYE, UIF, SDL, bank accounts and salary journal on each company.
- Bank rules: create `Bank Coding Rules` per journal/text/amount; the existing CSV bank import applies them when **Apply Bank Rules** is ticked.
- Push: set the `vuma_platform.push_url` system parameter and device push token before sending notifications.
- Webhooks: create endpoints per event; deliveries are queued on invoice/bill/payment posting and shipment validation.
- Dunning: create `Dunning Rules` per overdue day band; the daily cron generates and optionally emails letters.
- Fleet: create `Fleet Costs` for fuel, tolls, fines, insurance, licence and roadworthy entries; expiry fields feed daily alerts.
- Close: use the pre-seeded `Monthly Close Checklist` or build a company-specific template.
- Data Governance: configure company storage controls (region, encryption at rest, immutable backups, backup retention) on the company form; create compliance profiles per sector/jurisdiction; review and approve seeded draft storage rules with legal sign-off. Approved rules enforce retention/deletion/anonymisation blocks and drive retention scans and storage control audits.

## Deployment note

The existing `vuma_retail_ops` code in this repo is version `2.6.0`. Upgrade the
already-installed addons first (`-u vuma_retail_ops,...`) before installing these
eight new addons on a database created from an older snapshot.

## Validation performed

Tested on a clone of `vuma_retail` with Odoo 20: all eight modules install and
their post-install test suites pass (`/vuma_workforce,/vuma_quality_compliance,
/vuma_service_ops,/vuma_planning_ops,/vuma_finance_ops,/vuma_commercial_ops,
/vuma_platform_ops,/vuma_data_governance`).
