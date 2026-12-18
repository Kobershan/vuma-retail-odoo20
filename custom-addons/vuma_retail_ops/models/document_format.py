# -*- coding: utf-8 -*-
"""One place that decides how every printed document is laid out.

A *format* belongs to a document type (invoice, credit note, credit
application, letter of demand, statement, cash receipt) and holds an ordered
list of *sections* -- company header, addresses, line table, totals, barcode,
QR code and so on. Printing a document walks those sections in order, so
reordering them on screen reorders them on the page, and the orientation
chosen here is the orientation the PDF comes out on.

The orientation lives on a dedicated ``report.paperformat`` because that is
the only place wkhtmltopdf/paper-muncher reads it from. ``get_paperformat()``
on ``ir.actions.report`` is overridden to resolve the format of the record
*being printed*, so an invoice and a credit note sent through the same report
action can still come out on different orientations.
"""
from urllib.parse import quote

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_date, format_datetime

DOCUMENT_TYPES = [
    ('invoice', 'Invoice'),
    ('credit_note', 'Credit Note'),
    ('credit_application', 'Credit Application'),
    ('letter_of_demand', 'Letter of Demand'),
    ('statement', 'Debtor Statement'),
    ('cash_receipt', 'Cash Receipt'),
]

BLOCK_TYPES = [
    ('header', 'Company header'),
    ('logo', 'Company logo'),
    ('addresses', 'Customer addresses'),
    ('meta', 'Document details'),
    ('line_table', 'Line items'),
    ('totals', 'Totals and tax'),
    ('payment_terms', 'Payment terms and banking'),
    ('notes', 'Notes'),
    ('barcode', 'Barcode'),
    ('qr', 'QR code'),
    ('signature', 'Signature'),
    ('footer', 'Footer'),
]

# Which model a document type prints from, and the newest record of that type
# to use for a preview.
DOCUMENT_MODELS = {
    'invoice': ('account.move',
                [('move_type', '=', 'out_invoice'), ('state', '=', 'posted')]),
    'credit_note': ('account.move',
                    [('move_type', '=', 'out_refund'), ('state', '=', 'posted')]),
    'credit_application': ('vuma.debtor.form',
                           [('form_type', '=', 'credit_application')]),
    'letter_of_demand': ('vuma.dunning.letter', []),
    'statement': ('vuma.statement.wizard', []),
    'cash_receipt': ('vuma.cash.receipt', [('state', '=', 'posted')]),
}

# Report action that prints each document type through this format system.
DOCUMENT_REPORTS = {
    'invoice': 'vuma_retail_ops.action_report_formatted_document',
    'credit_note': 'vuma_retail_ops.action_report_formatted_document',
    'credit_application': 'vuma_retail_ops.action_report_formatted_form',
    'letter_of_demand': 'vuma_retail_ops.action_report_formatted_letter',
    'statement': 'vuma_retail_ops.action_report_formatted_statement',
    'cash_receipt': 'vuma_retail_ops.action_report_formatted_receipt',
}


class VumaDocumentFormat(models.Model):
    _name = 'vuma.document.format'
    _description = 'Document Format'
    _order = 'document_type, sequence, id'
    _inherit = ['mail.thread']

    name = fields.Char(required=True, tracking=True)
    document_type = fields.Selection(
        DOCUMENT_TYPES, required=True, index=True, tracking=True)
    sequence = fields.Integer(
        default=10,
        help="When more than one format covers a document type, the one with "
             "the lowest sequence is the one that prints.")
    active = fields.Boolean(default=True)
    orientation = fields.Selection(
        [('portrait', 'Portrait'), ('landscape', 'Landscape')],
        string='Page Orientation', default='portrait', required=True,
        tracking=True,
        help="Portrait prints tall and narrow, Landscape prints wide. This "
             "sets the paper the PDF is produced on.")
    paperformat_id = fields.Many2one(
        'report.paperformat', string='Paper', readonly=True, copy=False,
        help="Created automatically from the company's paper format. Only "
             "its orientation is driven by this record.")
    line_ids = fields.One2many(
        'vuma.document.block', 'format_id', string='Sections', copy=True)
    block_count = fields.Integer(compute='_compute_block_count')
    report_id = fields.Many2one(
        'ir.actions.report', compute='_compute_report_id',
        help="The print action that uses this format.")

    @api.depends('line_ids')
    def _compute_block_count(self):
        for fmt in self:
            fmt.block_count = len(fmt.line_ids)

    @api.depends('document_type')
    def _compute_report_id(self):
        for fmt in self:
            xmlid = DOCUMENT_REPORTS.get(fmt.document_type)
            fmt.report_id = self.env.ref(xmlid, raise_if_not_found=False)

    # ---------------------------------------------------------- resolution
    @api.model
    def _document_type_for(self, record):
        """The document type ``record`` prints as, or False."""
        model = record._name
        if model == 'account.move':
            if record.move_type == 'out_invoice':
                return 'invoice'
            if record.move_type == 'out_refund':
                return 'credit_note'
            return False
        if model == 'vuma.debtor.form':
            return ('credit_application'
                    if record.form_type == 'credit_application' else False)
        if model == 'vuma.dunning.letter':
            return 'letter_of_demand'
        if model == 'vuma.statement.wizard':
            return 'statement'
        if model == 'vuma.cash.receipt':
            return 'cash_receipt'
        return False

    @api.model
    def for_document_type(self, document_type):
        """The active format that prints ``document_type``, if there is one."""
        if not document_type:
            return self.browse()
        return self.search([
            ('document_type', '=', document_type),
            ('active', '=', True),
        ], order='sequence, id', limit=1)

    @api.model
    def for_record(self, record):
        """The active format for a record, browsing nothing if it has none."""
        if not record or not record.id:
            return self.browse()
        return self.for_document_type(self._document_type_for(record))

    @api.model
    def _vuma_default_blocks(self):
        """Sections used when a document type has no format of its own.

        Built in memory rather than stored, so deleting every format still
        prints a sensible document instead of a blank page.
        """
        Block = self.env['vuma.document.block']
        plan = (
            ('header', ''),
            ('meta', ''),
            ('addresses', ''),
            ('line_table', 'Details'),
            ('totals', ''),
            ('payment_terms', ''),
            ('qr', ''),
            ('footer', ''),
        )
        return [Block.new({
            'block_type': block_type,
            'title': title,
            'sequence': (index + 1) * 10,
            'visible': True,
            'payload': 'link',
        }) for index, (block_type, title) in enumerate(plan)]

    # ------------------------------------------------------------- paper
    def _vuma_paperformat(self):
        """Make sure this format owns a paper record with the right orientation."""
        self.ensure_one()
        if not self.paperformat_id:
            base = self.env.company.paperformat_id or self.env.ref(
                'base.paperformat_euro', raise_if_not_found=False)
            if not base:
                base = self.env['report.paperformat'].search([], limit=1)
            if not base:
                raise UserError(_(
                    'Configure a default paper format on the company first.'))
            self.paperformat_id = base.copy({
                'name': self.name,
                'default': False,
                'report_ids': [Command.clear()],
            })
        wanted = 'Landscape' if self.orientation == 'landscape' else 'Portrait'
        if self.paperformat_id.orientation != wanted:
            self.paperformat_id.orientation = wanted
        return self.paperformat_id

    @api.model_create_multi
    def create(self, vals_list):
        formats = super().create(vals_list)
        formats.filtered('active')._vuma_paperformat()
        return formats

    def write(self, vals):
        res = super().write(vals)
        if {'name', 'orientation', 'active', 'document_type'} & vals.keys():
            self.filtered('active')._vuma_paperformat()
        return res

    # ----------------------------------------------------------- content
    @api.model
    def _vuma_company(self, record):
        """The company whose letterhead this document carries."""
        for name in ('company_id', 'company_ids'):
            if name in record._fields:
                value = record[name]
                if value:
                    return value[:1] if name == 'company_ids' else value
        return self.env.company

    @api.model
    def _vuma_partner(self, record):
        if 'partner_id' in record._fields:
            return record.partner_id
        return self.env['res.partner'].browse()

    @api.model
    def _vuma_title(self, record):
        """The document's own name on the page: INVOICE, CREDIT NOTE, ..."""
        doc_type = self._document_type_for(record)
        return dict(DOCUMENT_TYPES).get(doc_type, '')

    @api.model
    def _vuma_text(self, value):
        """Render a value the way a printed document should read it."""
        import datetime as _dt
        if value is None or value is False or value == '':
            return ''
        if isinstance(value, _dt.datetime):
            return format_datetime(self.env, value)
        if isinstance(value, _dt.date):
            return format_date(self.env, value)
        if isinstance(value, float):
            return '%.2f' % value
        return str(value)

    @api.model
    def _vuma_currency(self, record):
        if 'currency_id' in record._fields and record.currency_id:
            return record.currency_id
        company = self._vuma_company(record)
        return company.currency_id or self.env.company.currency_id

    @api.model
    def _vuma_reference(self, record):
        if 'name' in record._fields and record.name:
            return record.name
        return record.display_name

    @api.model
    def _vuma_selection_label(self, record, field_name):
        field = record._fields.get(field_name)
        if not field or not record[field_name]:
            return False
        value = record[field_name]
        try:
            return dict(field._description_selection(record.env)).get(
                value, value)
        except Exception:      # noqa: BLE001 - fall back to the raw key
            return value

    @api.model
    def _vuma_addresses(self, record):
        """(heading, address lines) pairs for the addresses section."""
        def lines(partner):
            return [line for line in (partner.contact_address or '').split('\n')
                    if line.strip()]

        rows = []
        partner = self._vuma_partner(record)
        if partner:
            rows.append(('Bill To', lines(partner)))
            shipping = (record.partner_shipping_id
                        if 'partner_shipping_id' in record._fields else False)
            if shipping and shipping != partner:
                rows.append(('Ship To', lines(shipping)))
        company = self._vuma_company(record)
        if company and company.partner_id:
            rows.append((company.name, lines(company.partner_id)))
        return rows

    @api.model
    def _vuma_meta(self, record):
        """(label, value) pairs for the document details section."""
        rows = []

        def add(label, value):
            if value is None or value is False or value == '':
                return
            rows.append((label, self._vuma_text(value)))

        add(_('Reference'), self._vuma_reference(record))
        partner = self._vuma_partner(record)
        add(_('Customer'), partner.name)
        if 'invoice_date' in record._fields:
            add(_('Date'), record.invoice_date)
        elif 'date' in record._fields:
            add(_('Date'), record.date)
        if 'invoice_date_due' in record._fields:
            add(_('Due Date'), record.invoice_date_due)
        if 'date_to' in record._fields:
            add(_('Period To'), record.date_to)
        for field_name, label in (
                ('letter_type', _('Letter Type')),
                ('receipt_type', _('Receipt Type')),
                ('form_type', _('Form Type')),
                ('payment_state', _('Payment Status')),
                ('state', _('Status'))):
            add(label, self._vuma_selection_label(record, field_name))
        if 'reference' in record._fields and record.reference:
            add(_('Reference Given'), record.reference)
        if 'amount_overdue' in record._fields and record.amount_overdue:
            add(_('Amount Overdue'), record.amount_overdue)
        if 'employee_id' in record._fields and record.employee_id:
            add(_('Received By'), record.employee_id.name)
        return rows

    @api.model
    def _vuma_totals(self, record):
        """(label, amount) pairs for the totals section."""
        if record._name == 'account.move':
            return [
                (_('Untaxed Amount'), record.amount_untaxed),
                (_('Tax'), record.amount_tax),
                (_('Total'), record.amount_total),
                (_('Paid'), record.amount_total - record.amount_residual),
                (_('Balance Due'), record.amount_residual),
            ]
        if record._name == 'vuma.cash.receipt':
            return [
                (_('Amount Received'), record.amount),
                (_('Allocated To Invoices'), record.allocated_amount),
                (_('Not Yet Allocated'), record.unallocated_amount),
            ]
        if record._name == 'vuma.dunning.letter':
            return [(_('Amount Overdue'), record.amount_overdue)]
        if record._name == 'vuma.debtor.form':
            return [(_('Requested Credit Limit'),
                     record.requested_credit_limit)]
        if record._name == 'vuma.statement.wizard':
            data = record._get_statement_lines()
            return [
                (_('Opening Balance'), data['opening']),
                (_('Closing Balance'), data['closing']),
            ]
        return []

    @api.model
    def _vuma_lines(self, record):
        """Rows for the line items section.

        Each row is a dict with ``name`` always set, ``text`` for sections
        that are a label and a value rather than quantities and money, and
        the money columns left as None when they do not apply.
        """
        blank = {'qty': None, 'uom': '', 'price': None, 'discount': None,
                 'tax': '', 'subtotal': None, 'text': ''}
        rows = []
        if record._name == 'account.move':
            for line in record.invoice_line_ids:
                rows.append(dict(
                    blank, name=line.name or '',
                    qty=line.quantity,
                    uom=line.product_uom_id.name if line.product_uom_id else '',
                    price=line.price_unit,
                    discount=line.discount or None,
                    tax=', '.join(line.tax_ids.mapped('name')),
                    subtotal=line.price_subtotal,
                ))
        elif record._name == 'vuma.dunning.letter':
            for line in record._get_overdue_lines():
                rows.append(dict(
                    blank, name=line['reference'] or '',
                    text=line['description'] if 'description' in line else '',
                    qty=None, price=line['amount'], subtotal=line['amount'],
                ))
        elif record._name == 'vuma.statement.wizard':
            for line in record._get_statement_lines()['lines']:
                rows.append(dict(
                    blank,
                    name='%s  %s' % (line['date'], line['reference'] or ''),
                    text=line['description'] or '',
                    price=line['debit'] or None,
                    subtotal=line['balance'],
                ))
        elif record._name == 'vuma.cash.receipt':
            for invoice in record.invoice_ids:
                rows.append(dict(
                    blank, name=invoice.name or '',
                    text=invoice.company_id.name,
                    price=invoice.amount_residual,
                    subtotal=invoice.amount_residual,
                ))
        elif record._name == 'vuma.debtor.form':
            for label, value in (
                    (_('Requested Credit Limit'), record.requested_credit_limit),
                    (_('Account Holder'), record.account_holder),
                    (_('Bank'), record.bank_name),
                    (_('Account Number'), record.bank_account),
                    (_('Branch Code'), record.branch_code)):
                if value not in (None, '', False):
                    rows.append(dict(blank, name=label, text=str(value)))
        return rows

    @api.model
    def _vuma_payment_terms(self, record, block):
        """Terms text: the section's own text, else the document's own."""
        if block.text:
            return block.text
        if record._name == 'account.move':
            term = record.invoice_payment_term_id
            if term:
                return term.name
            return record.narration or ''
        if 'notes' in record._fields:
            return record.notes or ''
        return ''

    @api.model
    def _vuma_notes(self, record, block):
        if block.text:
            return block.text
        for field_name in ('body', 'narration', 'notes'):
            if field_name in record._fields and record[field_name]:
                return record[field_name]
        return ''

    # --------------------------------------------------------- scan codes
    @api.model
    def _vuma_base_url(self):
        """Where this database is being served from, right now."""
        try:
            from odoo.http import request
            if request is not None and getattr(request, 'httprequest', None):
                root = request.httprequest.url_root.rstrip('/')
                if root:
                    return root
        except Exception:      # noqa: BLE001 - no request outside HTTP calls
            pass
        base = self.env['ir.config_parameter'].sudo().get_str(
            'web.base.url') or ''
        return base.rstrip('/')

    @api.model
    def _vuma_scan_value(self, record, payload='link'):
        """What a barcode or QR code on ``record`` should carry.

        ``link`` is the logged-in backend page for the record, so scanning it
        opens the document. ``reference`` is the document's own number, which
        is short enough for any wand scanner to read reliably.
        """
        if not record or not record.id:
            return ''
        if payload == 'reference':
            return record.display_name or ''
        return '%s/odoo/%s/%s' % (
            self._vuma_base_url(), record._name, record.id)

    @api.model
    def _vuma_barcode_src(self, record, payload='link', width=700, height=60):
        value = self._vuma_scan_value(record, payload)
        if not value:
            return ''
        return ('/report/barcode/?barcode_type=Code128&value=%s&width=%s'
                '&height=%s' % (quote(value, safe=''), width, height))

    @api.model
    def _vuma_qr_src(self, record, payload='link', size=110):
        value = self._vuma_scan_value(record, payload)
        if not value:
            return ''
        # Deliberately not percent-encoded: the route takes the payload as a
        # path converter, and the link has to survive it intact so that
        # scanning really lands on this document.
        return '/report/barcode/QR/%s?width=%s&height=%s' % (
            value, size, size)

    # ----------------------------------------------------------- actions
    def action_preview(self):
        """Open the newest real document of this type, printed this way."""
        self.ensure_one()
        model, domain = DOCUMENT_MODELS.get(
            self.document_type, (None, None))
        if not model or model not in self.env:
            raise UserError(_(
                'The model that prints %s is not installed.') % self.name)
        record = self.env[model].search(domain, order='id desc', limit=1)
        if not record:
            raise UserError(_(
                'There is no %s yet to preview. Create one first, then come '
                'back and preview how it will print.') % dict(
                    DOCUMENT_TYPES)[self.document_type])
        report = self.env.ref(DOCUMENT_REPORTS[self.document_type])
        # config=False: without it Odoo sends an admin whose company has no
        # letterhead layout into the "configure your document layout" wizard
        # instead of printing. These formats carry their own letterhead, so
        # that detour is never what the user asked for.
        return report.report_action(record, config=False)

    def action_view_report(self):
        self.ensure_one()
        report = self.env.ref(DOCUMENT_REPORTS[self.document_type])
        return {
            'type': 'ir.actions.act_window',
            'name': report.name,
            'res_model': 'ir.actions.report',
            'view_mode': 'form',
            'res_id': report.id,
            'target': 'current',
        }


class VumaDocumentBlock(models.Model):
    _name = 'vuma.document.block'
    _description = 'Document Format Section'
    _order = 'sequence, id'

    format_id = fields.Many2one(
        'vuma.document.format', string='Format', required=True,
        ondelete='cascade', index=True)
    sequence = fields.Integer(
        default=10,
        help="Drag the rows to change the order the sections print in.")
    block_type = fields.Selection(
        BLOCK_TYPES, required=True, default='header')
    title = fields.Char(
        string='Heading', help="Shown above the section when Heading is ticked.")
    show_title = fields.Boolean(
        default=False, help="Print the heading above this section.")
    text = fields.Text(
        string='Text',
        help="Used by the Notes and Footer sections. Left empty they fall "
             "back to the document's own notes.")
    payload = fields.Selection(
        [('link', 'Link that opens the document'),
         ('reference', 'Document number')],
        string='Code Contains', default='link',
        help="What the Barcode and QR sections carry. A link opens the "
             "document in Odoo when scanned; the document number is shorter "
             "and easier for a wand scanner to read.")
    visible = fields.Boolean(default=True)

    @api.onchange('block_type')
    def _onchange_block_type(self):
        titles = {
            'header': 'Company',
            'addresses': 'Bill To',
            'meta': 'Document Details',
            'line_table': 'Details',
            'totals': 'Totals',
            'payment_terms': 'Payment Terms',
            'notes': 'Notes',
            'signature': 'Authorised By',
            'footer': '',
        }
        for block in self:
            if block.block_type in titles and not block.title:
                block.title = titles[block.block_type]


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def get_paperformat(self):
        """Print on the paper the record's document format asks for.

        Odoo reads the paper format off the report action, which knows nothing
        about which record is on the page. The render entry points below put
        the resolved format in the context, so a single report action can
        still send an invoice out as Portrait and a credit note as Landscape.
        """
        fmt_id = self.env.context.get('vuma_document_format_id')
        if fmt_id:
            fmt = self.env['vuma.document.format'].browse(fmt_id).exists()
            if fmt and fmt.paperformat_id:
                return fmt.paperformat_id
        return super().get_paperformat()

    @api.model
    def _vuma_format_for_render(self, report_ref, res_ids):
        """The document format of the first record about to be printed."""
        if not res_ids:
            return self.env['vuma.document.format']
        try:
            report = self._get_report(report_ref)
        except Exception:      # noqa: BLE001 - unknown ref, let the caller fail
            return self.env['vuma.document.format']
        model = report.model
        if not model or model not in self.env:
            return self.env['vuma.document.format']
        record = self.env[model].browse(res_ids).exists()[:1]
        if not record:
            return self.env['vuma.document.format']
        return self.env['vuma.document.format'].for_record(record)

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        fmt = self._vuma_format_for_render(report_ref, res_ids)
        if fmt:
            self = self.with_context(vuma_document_format_id=fmt.id)
        return super(IrActionsReport, self)._render_qweb_pdf(
            report_ref, res_ids=res_ids, data=data)

    def _render_qweb_html(self, report_ref, docids, data=None):
        fmt = self._vuma_format_for_render(report_ref, docids)
        if fmt:
            self = self.with_context(vuma_document_format_id=fmt.id)
        return super(IrActionsReport, self)._render_qweb_html(
            report_ref, docids, data=data)
