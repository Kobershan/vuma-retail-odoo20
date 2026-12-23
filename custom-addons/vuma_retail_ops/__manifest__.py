{
    "name": "Vuma Retail Operations",
    "version": "3.2.0",
    "category": "Sales/Retail",
    "summary": "Complete retail operations layer: procurement control, stock counts, "
               "POD and trips, debtor management, creditor claims and rebates, "
               "cash office and field approvals.",
    "description": """
Vuma Retail Operations
======================

The operational control layer that sits on top of the existing Vuma addons:

* purchase approvals, quote comparison, goods-receiving claims, returns to
  supplier, supplier agreements, rebates, supplier assets and scorecards;
* stock-take approval, cycle counts and consolidated picking by town;
* free-form pack sizes on one item (50ml, 1L, 6 Pack, Pallet), each with its
  own stock, barcode and price, and a retail-price-calculator table on the
  Pack Sizes tab (landed cost, gross profit %, markup %, new selling prices
  excluding and including VAT, current selling price and activation);
* product tabs for general details, a <b>Costing</b> tab (gross cost,
  transport, import duty and the other landed costs up to the nett cost,
  with the batch price points behind it) and a <b>Prices</b> tab (VAT
  treatment, a base markup / selling price and one row per price list and
  pack size, each one filling the others in off the landed cost), details,
  suppliers, recipes, printable
  shelf / price / barcode labels and used-in components, plus a stock
  department on every product;
* COD, Account and Intercompany price lists per item and pack size, a
  maximum discount % shared between the product and the customer profile
  (the stricter of the two wins), and allowed price lists on a customer
  profile where the Intercompany list is reserved for our own stores in
  the group;
* order checks, quote revisions, add-only customer maintenance, linked
  customers and live uplift approval;
* a Customer 360 tab with billing and delivery details, multiple contacts
  with mandatory email, account rating, customer groups, credit terms, a
  customer default discount and a combined invoice / credit note / payment
  history with a running balance;
* drag-and-drop Supplier Groups mirroring Customer Groups (allocation wizard,
  bulk list actions and the multi-select groups board);
* a Customer Settings screen behind the Customer tab with the account's
  name, address, VAT number, trading times, contact details and a logo
  uploaded once and printed on that customer's invoices and statements;
* per-customer automatic statement dates, with a daily cron that emails the
  previous month's statement when it falls due;
* supplier-specific stock codes on each item, with one-click creation of one
  RFQ per supplier and the supplier code printed on the RFQ;
* dispatch trips, trip expenses, proof of delivery, delivery returns, failed
  deliveries and delivery KPIs;
* debtor ratings, consolidated statements, letters, forms, collections
  worklist and cashflow forecast;
* fixed assets, budgets, tax packs and an audit log;
* cash receipts, trip floats, cash-up sessions and cash exceptions.
""",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": [
        "base",
        "mail",
        "portal",
        "web",
        "sale_management",
        "sale_margin",
        "purchase_stock",
        "stock",
        "stock_landed_costs",
        "mrp",
        "fleet",
        "fleet_maintenance",
        "account",
        "cognify_remittance",
        "customer_goods_pickup",
        "vuma_multi_tenant",
        "vuma_picking_slip",
        "vuma_credit_hold",
        "cognify_management_reports",
        "cognify_expiry_manager",
        "contacts",
    ],
    "data": [
        "security/vuma_retail_ops_security.xml",
        "security/ir.access.csv",
        "data/ir_sequence.xml",
        "data/vuma_retail_ops_data.xml",
        "data/pack_size_data.xml",
        "data/vuma_price_list_data.xml",
        "data/product_label_design_data.xml",
        "data/out_of_stock_data.xml",
        "data/document_format_data.xml",
        "views/approval_views.xml",
        "views/res_config_settings_views.xml",
        "views/procurement_views.xml",
        "views/supplier_codes_views.xml",
        "views/out_of_stock_views.xml",
        "views/stock_views.xml",
        "views/pack_size_views.xml",
        "views/product_catalogue_views.xml",
        "views/product_label_design_views.xml",
        "views/price_list_views.xml",
        "views/cod_payment_views.xml",
        "views/sales_views.xml",
        "views/dispatch_views.xml",
        "views/staff_location_views.xml",
        "views/route_views.xml",
        "views/debtor_views.xml",
        "views/customer_views.xml",
        "views/customer_group_allocate_views.xml",
        "views/customer_group_board_views.xml",
        "views/supplier_group_views.xml",
        "views/supplier_group_allocate_views.xml",
        "views/supplier_group_board_views.xml",
        "views/partner_lists_views.xml",
        "views/partner_domain_views.xml",
        "views/creditor_profile_views.xml",
        "views/creditor_views.xml",
        "views/classification_views.xml",
        "views/accounting_views.xml",
        "views/cash_views.xml",
        "views/report_views.xml",
        "views/document_format_views.xml",
        "report/document_format_templates.xml",
        "report/document_format_actions.xml",
        "report/document_scan_codes.xml",
        "report/report_templates.xml",
        "report/creditor_templates.xml",
        "report/supplier_code_templates.xml",
        "report/report_actions.xml",
        "report/product_label_templates.xml",
        "report/product_label_actions.xml",
        "data/mail_templates.xml",
        "data/access_functions.xml",
        "views/access_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "vuma_retail_ops/static/src/chatter/chatter_collapse.xml",
            "vuma_retail_ops/static/src/chatter/chatter_collapse.js",
            "vuma_retail_ops/static/src/chatter/chatter_collapse.scss",
            "vuma_retail_ops/static/src/js/vehicle_tracker.js",
            "vuma_retail_ops/static/src/xml/vehicle_tracker.xml",
            "vuma_retail_ops/static/src/scss/vehicle_tracker.scss",
            "vuma_retail_ops/static/src/js/customer_group_board.js",
            "vuma_retail_ops/static/src/xml/customer_group_board.xml",
            "vuma_retail_ops/static/src/scss/customer_group_board.scss",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
}
