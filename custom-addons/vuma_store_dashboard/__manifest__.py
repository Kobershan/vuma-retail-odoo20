{
    "name": "Vuma Store Dashboard",
    "version": "1.0.1",
    "category": "Sales/Retail",
    "summary": "Bagisto-style store dashboard: overall and today's details, "
               "total sales bar chart, top products, top customers and stock threshold.",
    "author": "Vuma Retail",
    "license": "LGPL-3",
    "depends": ["web", "sale_management", "account", "stock", "board",
                "hr_attendance", "maintenance", "point_of_sale",
                "spreadsheet_dashboard", "vuma_retail_ops",
                "cognify_management_reports"],
    "data": [
        "views/dashboard_templates.xml",
        "views/menu.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "vuma_store_dashboard/static/src/js/dashboard.js",
            "vuma_store_dashboard/static/src/css/dashboard.css",
        ],
    },
    "installable": True,
    "application": True,
}
