# -*- coding: utf-8 -*-
"""Stock ageing and slow-moving SQL report."""
from odoo import fields, models


class VumaStockAgeing(models.Model):
    _name = 'vuma.stock.ageing'
    _description = 'Stock Ageing'
    _auto = False
    _log_access = False
    _order = 'age_days desc, quantity desc'

    quant_id = fields.Integer(string='Quant', readonly=True)
    product_id = fields.Many2one('product.product', string='Product', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    location_id = fields.Many2one('stock.location', string='Location', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch', readonly=True)
    quantity = fields.Float(string='Quantity', readonly=True)
    unit_cost = fields.Float(string='Unit Cost', readonly=True)
    value = fields.Float(string='Value', readonly=True)
    in_date = fields.Date(string='Received On', readonly=True)
    age_days = fields.Integer(string='Age (days)', readonly=True)
    age_bucket = fields.Selection(
        [('0_30', '0-30 days'), ('31_60', '31-60 days'),
         ('61_90', '61-90 days'), ('90_plus', '90+ days')],
        string='Age Bucket', readonly=True)
    last_move_date = fields.Date(string='Last Stock Movement', readonly=True)

    def init(self):
        from odoo import tools
        tools.drop_view_if_exists(self.env.cr, 'vuma_stock_ageing')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW vuma_stock_ageing AS (
                SELECT
                    ROW_NUMBER() OVER (ORDER BY q.id) AS id,
                    q.id AS quant_id,
                    q.product_id AS product_id,
                    q.company_id AS company_id,
                    q.location_id AS location_id,
                    q.lot_id AS lot_id,
                    q.quantity AS quantity,
                    COALESCE((pp.standard_price ->> q.company_id::text)::double precision, 0) AS unit_cost,
                    q.quantity * COALESCE((pp.standard_price ->> q.company_id::text)::double precision, 0) AS value,
                    q.in_date::date AS in_date,
                    GREATEST(CURRENT_DATE - q.in_date::date, 0) AS age_days,
                    CASE
                        WHEN CURRENT_DATE - q.in_date::date <= 30 THEN '0_30'
                        WHEN CURRENT_DATE - q.in_date::date <= 60 THEN '31_60'
                        WHEN CURRENT_DATE - q.in_date::date <= 90 THEN '61_90'
                        ELSE '90_plus'
                    END AS age_bucket,
                    (SELECT MAX(sml.date)::date FROM stock_move_line sml
                      WHERE sml.product_id = q.product_id
                        AND sml.location_id = q.location_id
                        AND sml.state = 'done') AS last_move_date
                FROM stock_quant q
                JOIN stock_location sl ON sl.id = q.location_id
                JOIN product_product pp ON pp.id = q.product_id
                WHERE sl.usage = 'internal' AND q.quantity > 0
            )
        """)
