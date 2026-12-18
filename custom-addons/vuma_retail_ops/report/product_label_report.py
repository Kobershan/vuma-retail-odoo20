# -*- coding: utf-8 -*-
"""Report values and print bookkeeping for product labels."""
from odoo import api, fields, models


class ReportVumaProductLabel(models.AbstractModel):
    _name = 'report.vuma_retail_ops.report_vuma_product_label'
    _description = 'Product Label Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        labels = self.env['vuma.product.label'].browse(docids)
        now = fields.Datetime.now()
        print_docs = []
        for label in labels:
            copies = max(1, int(label.copies or 1))
            # Clamp accidental huge runs: a label sheet should be printable,
            # not a way to exhaust the worker.
            copies = min(copies, 500)
            label.write({
                'last_printed': now,
                'print_count': (label.print_count or 0) + copies,
            })
            print_docs.extend([label] * copies)
        columns = 3
        if labels:
            columns = max(1, int(labels[0].report_columns_per_row or 3))
        return {
            'docids': docids,
            'docs': labels,
            'print_docs': print_docs,
            'columns': columns,
            'data': data or {},
        }
