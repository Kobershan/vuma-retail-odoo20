# -*- coding: utf-8 -*-
"""CSV export of a SARS return for working papers / tax practitioner."""
import csv
import io

from odoo import http
from odoo.http import Response, request


class VumaSarsExport(http.Controller):
    @http.route('/vuma/sars/export/<int:return_id>', type='http', auth='public',
                methods=['GET'], csrf=False)
    def export_return(self, return_id=None, **kwargs):
        if request.env.user._is_public():
            return Response('Not authenticated', status=401)
        record = request.env['vuma.sars.return'].browse(return_id)
        if not record.exists():
            return Response('Not found', status=404)
        record.check_access_rights('read')
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Vuma SARS Return Export'])
        writer.writerow(['Reference', record.name])
        writer.writerow(['Company', record.company_id.name])
        writer.writerow(['Return Type', dict(
            record._fields['return_type'].selection).get(record.return_type)])
        writer.writerow(['Period', record.period_label])
        writer.writerow(['From', record.date_from])
        writer.writerow(['To', record.date_to])
        writer.writerow(['Due Date', record.due_date])
        writer.writerow(['Status', record.state])
        writer.writerow(['SARS Reference', record.sars_reference or ''])
        writer.writerow([])
        if record.return_type == 'vat201':
            rows = [
                ('1 Standard rated supplies', record.vat_standard_supplies),
                ('2 Zero rated supplies', record.vat_zero_supplies),
                ('2A Zero rated exports', record.vat_zero_exports),
                ('3 Exempt supplies', record.vat_exempt_supplies),
                ('4 Total supplies', record.vat_total_supplies),
                ('5 Output VAT', record.vat_output_tax),
                ('6 Input VAT - capital goods', record.vat_input_capital),
                ('7 Input VAT - other goods', record.vat_input_other),
                ('8 Input VAT - services', record.vat_input_services),
                ('9 Total input VAT', record.vat_total_input),
                ('10 VAT payable / refundable', record.vat_net),
                ('11 Credit brought forward', record.vat_credit_brought_forward),
            ]
        elif record.return_type in ('emp201', 'emp501'):
            rows = [
                ('PAYE', record.paye_amount),
                ('UIF', record.uif_amount),
                ('SDL', record.sdl_amount),
                ('Gross payroll', record.gross_payroll),
                ('Employees', record.employee_count),
            ]
        else:
            rows = [
                ('Taxable income', record.taxable_income),
                ('Estimated tax', record.estimated_tax),
                ('Tax credits', record.tax_credits),
                ('Turnover', record.turnover),
                ('Other amount', record.other_amount),
            ]
        for label, value in rows:
            writer.writerow([label, value])
        writer.writerow([])
        writer.writerow(['Amount due', record.amount_due])
        writer.writerow(['Penalty', record.penalty_amount])
        writer.writerow(['Interest', record.interest_amount])
        writer.writerow(['Amount paid', record.amount_paid])
        writer.writerow(['Balance due', record.balance_due])
        writer.writerow(['Notes', (record.notes or '').replace('\n', ' ')])
        filename = '%s.csv' % (record.name or 'sars-return').replace('/', '-')
        return Response(
            output.getvalue(),
            content_type='text/csv; charset=utf-8',
            headers=[('Content-Disposition', 'attachment; filename="%s"' % filename)],
        )
