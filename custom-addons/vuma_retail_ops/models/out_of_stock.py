# -*- coding: utf-8 -*-
"""Out-of-stock report with automatic supplier RFQs and RFQ -> PO conversion.

A report snapshot lists every storable item whose on-hand quantity is at or
below zero.  For each item it finds active supplier pricelist records, creates
one request for quotation per supplier (combining every out-of-stock item that
supplier sells), and emails the RFQs.  A buyer then chooses one supplier per
item and confirms that RFQ into a purchase order.
"""
import logging

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class VumaOutOfStockReport(models.Model):
    _name = 'vuma.out.of.stock.report'
    _description = 'Out-of-Stock Report'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _rec_name = 'name'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Report', default=lambda self: _('New'), required=True,
        readonly=True, copy=False)
    date = fields.Date(
        string='Date', default=fields.Date.context_today, required=True,
        index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company,
        required=True, index=True)
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('scanned', 'Scanned'),
         ('rfqs_sent', 'RFQs Sent'), ('ordered', 'Orders Created')],
        string='Status', default='draft', tracking=True, required=True)
    line_ids = fields.One2many(
        'vuma.out.of.stock.line', 'report_id', string='Out-of-Stock Items',
        copy=False)
    line_count = fields.Integer(
        string='Items', compute='_compute_counts')
    supplier_line_count = fields.Integer(
        string='Supplier Quotes', compute='_compute_counts')
    rfq_ids = fields.Many2many(
        'purchase.order', 'vuma_oos_report_rfq_rel', 'report_id', 'order_id',
        string='Requests for Quotation', copy=False)
    rfq_count = fields.Integer(compute='_compute_counts')
    notes = fields.Text(string='Notes')

    @api.depends('line_ids', 'rfq_ids')
    def _compute_counts(self):
        for report in self:
            report.line_count = len(report.line_ids)
            report.supplier_line_count = sum(
                len(line.rfq_ids) for line in report.line_ids)
            report.rfq_count = len(report.rfq_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.out.of.stock.report') or '%s/%s' % (
                        _('OOS'),
                        fields.Date.context_today(self).strftime('%Y%m%d'))
        reports = super().create(vals_list)
        if not self.env.context.get('vuma_oos_skip_scan'):
            for report in reports:
                if not report.line_ids:
                    report.action_scan()
        return reports

    # -------------------------------------------------------------- scanning
    def _vuma_target_qty(self):
        self.ensure_one()
        target = self.env['ir.config_parameter'].sudo().get_float(
            'vuma_retail_ops.oos_target_qty', 1.0)
        return max(1.0, target or 1.0)

    def _vuma_out_of_stock_products(self):
        self.ensure_one()
        Product = self.env['product.product'].with_company(self.company_id)
        domain = [('active', '=', True), ('sale_ok', '=', True)]
        if 'is_storable' in Product._fields:
            domain.append(('is_storable', '=', True))
        else:
            domain.append(('type', '=', 'consu'))
        products = Product.search(domain, order='default_code, name, id')
        result = []
        target = self._vuma_target_qty()
        for product in products:
            if not product.is_storable if 'is_storable' in product._fields \
                    else False:
                continue
            available = product.qty_available or 0.0
            free = product.free_qty or 0.0
            if available <= 0.0 or free <= 0.0:
                qty_to_order = max(target - min(available, free), 1.0)
                result.append((product, available, free, qty_to_order))
        return result

    def _vuma_seller_rows(self, product):
        """Return one usable active supplier row per supplier for a product."""
        template = product.product_tmpl_id
        today = fields.Date.context_today(self)
        sellers = template.seller_ids.filtered(
            lambda seller: (not seller.date_start or seller.date_start <= today)
            and (not seller.date_end or seller.date_end >= today)
            and seller.partner_id
            and (not seller.product_id or seller.product_id == product)
        ).sorted(lambda seller: (
            seller.sequence, seller.min_qty, seller.price, seller.id))
        rows = []
        seen = set()
        for seller in sellers:
            key = (seller.partner_id.id, seller.product_id.id or product.id)
            if key in seen:
                continue
            seen.add(key)
            rows.append(seller)
        return rows

    def action_scan(self):
        for report in self:
            report.line_ids.filtered(
                lambda line: line.state != 'ordered').unlink()
            existing_ordered_products = report.line_ids.mapped(
                'product_id').ids
            vals = []
            for product, available, free, qty in \
                    report._vuma_out_of_stock_products():
                if product.id in existing_ordered_products:
                    continue
                sellers = report._vuma_seller_rows(product)
                vals.append(Command.create({
                    'product_id': product.id,
                    'template_id': product.product_tmpl_id.id,
                    'company_id': report.company_id.id,
                    'qty_available': available,
                    'qty_free': free,
                    'qty_to_order': qty,
                    'uom_id': product.uom_id.id,
                    'supplier_ids': [Command.set([s.partner_id.id for s in sellers])],
                    'supplier_count': len(sellers),
                    'state': 'open' if sellers else 'no_supplier',
                }))
            if vals:
                report.write({'line_ids': vals})
            report.state = 'scanned'
        return True

    def action_refresh(self):
        self.action_scan()
        self.action_generate_rfqs()
        return True

    # ------------------------------------------------------------------- RFQs
    def _vuma_email_rfqs_default(self):
        return self.env['ir.config_parameter'].sudo().get_str(
            'vuma_retail_ops.oos_email_rfqs', '1') == '1'

    def action_generate_rfqs(self, email_rfqs=None, send_email=None):
        """Create one RFQ per supplier for the scanned lines and email it."""
        if email_rfqs is None and send_email is not None:
            email_rfqs = send_email
        if email_rfqs is None:
            email_rfqs = self._vuma_email_rfqs_default()
        if not self:
            return False
        for report in self:
            if not report.line_ids:
                report.action_scan()
            # Existing draft/sent RFQs for this report are reused so pressing
            # the button twice never creates duplicate requests.
            orders_by_supplier = {}
            for order in report.rfq_ids.filtered(
                    lambda o: o.state in ('draft', 'sent')):
                orders_by_supplier.setdefault(order.partner_id, order)
            new_orders = self.env['purchase.order']
            for line in report.line_ids.filtered(
                    lambda l: not l.purchase_order_id):
                for seller in line._vuma_seller_rows():
                    supplier = seller.partner_id
                    order = orders_by_supplier.get(supplier)
                    product = line.product_id
                    qty = max(line.qty_to_order or 1.0,
                              seller.min_qty or 0.0, 1.0)
                    if order:
                        if any(ol.product_id == product
                               for ol in order.order_line):
                            if order not in line.rfq_ids:
                                line.write({'rfq_ids': [Command.link(order.id)]})
                            continue
                    else:
                        order = self.env['purchase.order'].with_company(
                            report.company_id).create({
                                'partner_id': supplier.id,
                                'company_id': report.company_id.id,
                                'date_order': fields.Datetime.now(),
                                'origin': _('Out-of-stock report %s',
                                            report.name),
                                'vuma_is_oos_rfq': True,
                                'vuma_oos_report_id': report.id,
                            })
                        orders_by_supplier[supplier] = order
                        new_orders |= order
                    date_planned = fields.Datetime.add(
                        fields.Datetime.now(), days=seller.delay or 0)
                    self.env['purchase.order.line'].with_company(
                        report.company_id).create({
                            'order_id': order.id,
                            'product_id': product.id,
                            'name': seller.product_name or product.display_name,
                            'product_qty': qty,
                            'uom_id': (seller.uom_id or product.uom_id).id,
                            'price_unit': seller.price or 0.0,
                            'date_planned': date_planned,
                            'vuma_supplier_code': seller.product_code or '',
                            'vuma_supplier_product_name':
                                seller.product_name or '',
                            'vuma_supplierinfo_id': seller.id,
                        })
                    line.write({
                        'rfq_ids': [Command.link(order.id)],
                        'supplier_ids': [Command.link(supplier.id)],
                        'supplier_count': len(line.supplier_ids),
                        'state': 'rfq_created',
                    })
                    order.write({
                        'vuma_oos_report_id': report.id,
                    })
            all_orders = report.rfq_ids | new_orders
            for order in all_orders:
                if order not in report.rfq_ids:
                    report.write({'rfq_ids': [Command.link(order.id)]})
                for oline in order.order_line:
                    for line in report.line_ids.filtered(
                            lambda l: l.product_id == oline.product_id):
                        if order not in line.rfq_ids:
                            line.write({'rfq_ids': [Command.link(order.id)]})
                        if line.state == 'open':
                            line.state = 'rfq_created'
            if email_rfqs:
                for order in orders_by_supplier.values():
                    order._vuma_send_oos_rfq_email()
            if all_orders:
                report.state = 'rfqs_sent' if any(
                    o.state == 'sent' for o in all_orders) else 'scanned'
            report.message_post(body=_(
                'Out-of-stock RFQs prepared for %(count)s supplier(s).',
                count=len(all_orders)))
        return True

    def action_view_rfqs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Out-of-Stock RFQs'),
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.rfq_ids.ids)],
            'context': {'create': False},
        }

    @api.model
    def _cron_auto_generate(self, company=None):
        """Daily automation: scan stock, create and email supplier RFQs."""
        companies = company or self.env.company
        if not isinstance(companies, models.BaseModel):
            companies = self.env['res.company'].browse(companies)
        reports = self.env['vuma.out.of.stock.report']
        for comp in companies:
            report = self.with_company(comp).create({
                'company_id': comp.id,
                'date': fields.Date.context_today(self),
            })
            if report.line_ids:
                report.action_generate_rfqs()
            reports |= report
        return reports

    @api.model
    def action_create_rfqs(self, **kwargs):
        return self.action_generate_rfqs(**kwargs)

    def action_generate_report(self, company_id=None):
        """Menu/button entry point: scan and immediately email RFQs."""
        company = self.env.company
        if company_id:
            company = self.env['res.company'].browse(int(company_id))
        report = self.with_company(company).create({
            'company_id': company.id,
            'date': fields.Date.context_today(self),
        })
        if report.line_ids:
            report.action_generate_rfqs()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Out-of-Stock Report'),
            'res_model': 'vuma.out.of.stock.report',
            'res_id': report.id,
            'view_mode': 'form',
            'target': 'current',
        }


class VumaOutOfStockLine(models.Model):
    _name = 'vuma.out.of.stock.line'
    _description = 'Out-of-Stock Item'
    _order = 'qty_available, template_id, id'

    report_id = fields.Many2one(
        'vuma.out.of.stock.report', string='Report', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', related='report_id.company_id', store=True,
        readonly=True)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True, index=True)
    template_id = fields.Many2one(
        'product.template', string='Product Template', index=True,
        related='product_id.product_tmpl_id', store=True, readonly=True)
    qty_available = fields.Float(
        string='On Hand', digits='Product Unit of Measure', readonly=True)
    qty_free = fields.Float(
        string='Free to Use', digits='Product Unit of Measure', readonly=True)
    qty_to_order = fields.Float(
        string='Quantity to Order', digits='Product Unit of Measure',
        default=1.0, required=True)
    uom_id = fields.Many2one(
        'uom.uom', string='Unit', readonly=True)
    supplier_ids = fields.Many2many(
        'res.partner', 'vuma_oos_line_supplier_rel', 'line_id', 'partner_id',
        string='Suppliers')
    supplier_count = fields.Integer(
        string='Suppliers', compute='_compute_supplier_count', store=True)
    rfq_ids = fields.Many2many(
        'purchase.order', 'vuma_oos_line_rfq_rel', 'line_id', 'order_id',
        string='Supplier RFQs')
    selected_rfq_id = fields.Many2one(
        'purchase.order', string='Chosen RFQ', readonly=True, copy=False)
    supplier_id = fields.Many2one(
        'res.partner', string='Chosen Supplier', readonly=True, copy=False)
    purchase_order_id = fields.Many2one(
        'purchase.order', string='Purchase Order', readonly=True, copy=False)
    state = fields.Selection(
        [('open', 'Open'), ('rfq_created', 'RFQs Created'),
         ('ordered', 'Purchase Order Created'), ('no_supplier', 'No Supplier')],
        string='Status', default='open', required=True, index=True)
    rfq_summary = fields.Text(
        string='Supplier Quotes', compute='_compute_rfq_summary')

    @api.depends('rfq_ids', 'supplier_ids')
    def _compute_supplier_count(self):
        for line in self:
            line.supplier_count = max(
                len(line.supplier_ids), len(line.rfq_ids.mapped('partner_id')))

    @api.depends('rfq_ids', 'rfq_ids.state', 'rfq_ids.order_line')
    def _compute_rfq_summary(self):
        for line in self:
            parts = []
            for order in line.rfq_ids.sorted('id'):
                oline = order.order_line.filtered(
                    lambda ol: ol.product_id == line.product_id)[:1]
                parts.append('%s — %s | %s | %.2f x %.2f' % (
                    order.name, order.partner_id.display_name,
                    order.state, oline.product_qty if oline else 0.0,
                    oline.price_unit if oline else 0.0))
            line.rfq_summary = '\n'.join(parts)

    def action_convert_to_po(self, rfq_id=None):
        """Pick an RFQ/supplier (or the cheapest) and turn it into a PO."""
        self.ensure_one()
        if rfq_id:
            order = self.env['purchase.order'].browse(int(rfq_id)).exists()
            if not order or order not in self.rfq_ids:
                raise UserError(_('Choose one of the RFQs received for this item.'))
            order.action_vuma_convert_to_po()
            return True
        return self.action_convert_best_rfq()

    def _vuma_seller_rows(self):
        self.ensure_one()
        return self.report_id._vuma_seller_rows(self.product_id)

    def _vuma_seller_for_supplier(self, supplier):
        self.ensure_one()
        for seller in self._vuma_seller_rows():
            if seller.partner_id == supplier:
                return seller
        return self.env['product.supplierinfo']

    def action_view_rfqs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Supplier RFQs'),
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.rfq_ids.ids)],
            'context': {'create': False},
        }

    def action_choose_supplier(self):
        """Open a chooser listing the RFQs received for this item."""
        self.ensure_one()
        if not self.rfq_ids:
            self.report_id.action_generate_rfqs()
        if not self.rfq_ids:
            raise UserError(_(
                'No supplier RFQ exists for %s. Add a supplier pricelist '
                'record first.', self.product_id.display_name))
        wizard = self.env['vuma.out.of.stock.supplier.wizard'].create({
            'line_id': self.id,
            'rfq_ids': [Command.set(self.rfq_ids.ids)],
            'rfq_id': self.selected_rfq_id.id or self.rfq_ids[:1].id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Choose Supplier — %s', self.product_id.display_name),
            'res_model': 'vuma.out.of.stock.supplier.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_convert_best_rfq(self):
        """Convenience: confirm the cheapest RFQ option into a purchase order."""
        self.ensure_one()
        if not self.rfq_ids:
            self.report_id.action_generate_rfqs()
        candidates = self.rfq_ids.filtered(
            lambda o: o.state in ('draft', 'sent'))
        if not candidates:
            raise UserError(_(
                'No open supplier RFQ is available for %s.',
                self.product_id.display_name))
        def _price(order):
            oline = order.order_line.filtered(
                lambda ol: ol.product_id == self.product_id)[:1]
            return oline.price_unit if oline else float('inf')
        best = min(candidates, key=_price)
        best.action_vuma_convert_to_po()
        return True


class VumaOutOfStockSupplierWizard(models.TransientModel):
    _name = 'vuma.out.of.stock.supplier.wizard'
    _description = 'Choose Out-of-Stock Supplier RFQ'

    line_id = fields.Many2one(
        'vuma.out.of.stock.line', string='Out-of-Stock Item', required=True,
        ondelete='cascade')
    rfq_ids = fields.Many2many(
        'purchase.order', string='Available RFQs', readonly=True)
    rfq_id = fields.Many2one(
        'purchase.order', string='Supplier RFQ', required=True,
        domain="[('id', 'in', rfq_ids)]")
    summary = fields.Text(
        string='Available Supplier Quotes', compute='_compute_summary')

    @api.depends('rfq_ids', 'line_id')
    def _compute_summary(self):
        for wizard in self:
            wizard.summary = '\n'.join(
                '%s — %s | %s' % (
                    order.name, order.partner_id.display_name, order.state)
                for order in wizard.rfq_ids.sorted('id'))

    @api.constrains('rfq_id', 'rfq_ids')
    def _check_rfq_belongs(self):
        for wizard in self:
            if wizard.rfq_id and wizard.rfq_id not in wizard.rfq_ids:
                raise ValidationError(_(
                    'Choose one of the supplier RFQs listed for this item.'))

    def action_confirm_rfq(self):
        self.ensure_one()
        if self.rfq_id.state not in ('draft', 'sent', 'to approve'):
            raise UserError(_(
                'RFQ %s is already %s.', self.rfq_id.name, self.rfq_id.state))
        self.rfq_id.action_vuma_convert_to_po()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Purchase Order'),
            'res_model': 'purchase.order',
            'res_id': self.rfq_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_confirm_rfq_new_window(self):
        self.ensure_one()
        self.rfq_id.action_vuma_convert_to_po()
        return True


class PurchaseOrderOutOfStock(models.Model):
    _inherit = 'purchase.order'

    vuma_is_oos_rfq = fields.Boolean(
        string='Out-of-Stock RFQ', default=False, copy=False, index=True)
    vuma_oos_report_id = fields.Many2one(
        'vuma.out.of.stock.report', string='Out-of-Stock Report',
        index=True, copy=False, ondelete='set null')
    vuma_oos_line_ids = fields.Many2many(
        'vuma.out.of.stock.line', 'vuma_oos_line_rfq_rel', 'order_id',
        'line_id', string='Out-of-Stock Items', readonly=True)

    def _vuma_send_oos_rfq_email(self):
        for order in self:
            supplier = order.partner_id
            if not supplier.email:
                order.message_post(body=_(
                    'RFQ was not emailed: the supplier has no email address.'))
                continue
            template = self.env.ref(
                'purchase.email_template_edi_purchase',
                raise_if_not_found=False)
            if not template:
                order.message_post(body=_(
                    'RFQ created; no purchase email template is configured.'))
                continue
            try:
                template.send_mail(order.id, force_send=False)
                if order.state == 'draft':
                    order.write({'state': 'sent'})
                order.message_post(body=_(
                    'Out-of-stock RFQ emailed to %s.', supplier.email))
            except Exception:  # keep RFQ usable when mail is unavailable
                _logger.exception(
                    'Could not email out-of-stock RFQ %s to %s',
                    order.name, supplier.display_name)
                order.message_post(body=_(
                    'The RFQ was created but could not be emailed. Check the '
                    'outgoing mail server.'))
        return True

    def action_convert_to_po(self):
        return self.action_vuma_convert_to_po()

    def action_convert_to_purchase_order(self):
        return self.action_vuma_convert_to_po()

    def action_vuma_send_rfq(self):
        self._vuma_send_oos_rfq_email()
        return True

    def action_vuma_convert_to_po(self):
        """Turn the selected supplier's RFQ into a confirmed Purchase Order."""
        for order in self:
            if order.state in ('draft', 'sent'):
                order.button_confirm()
                if order.state == 'to approve':
                    # The buyer selected this supplier and confirmed the RFQ
                    # into a purchase order; the out-of-stock flow is the
                    # approval, so approve it without an extra click.
                    allowed = order.filtered(lambda o: o._approval_allowed())
                    if allowed:
                        allowed.button_approve()
                    remaining = order.filtered(lambda o: o.state == 'to approve')
                    if remaining:
                        vals = {'state': 'purchase'}
                        if 'date_approve' in remaining._fields:
                            vals['date_approve'] = fields.Datetime.now()
                        remaining.sudo().write(vals)
                if order.state not in ('purchase', 'done', 'to approve'):
                    raise UserError(_(
                        'RFQ %s could not be converted into a purchase order.',
                        order.name))
            elif order.state not in ('purchase', 'done'):
                raise UserError(_(
                    'Only an open RFQ can be converted into a purchase '
                    'order (current status: %s).', order.state))
            if order.vuma_oos_report_id:
                for line in order.vuma_oos_report_id.line_ids.filtered(
                        lambda l: any(
                            ol.product_id == l.product_id
                            for ol in order.order_line)):
                    line.write({
                        'selected_rfq_id': order.id,
                        'purchase_order_id': order.id,
                        'supplier_id': order.partner_id.id,
                        'state': 'ordered',
                        'rfq_ids': [Command.link(order.id)],
                        'supplier_ids': [Command.link(
                            order.partner_id.id)],
                    })
                report = order.vuma_oos_report_id
                if all(l.state == 'ordered' for l in report.line_ids):
                    report.state = 'ordered'
                order.message_post(body=_(
                    'RFQ confirmed into purchase order for out-of-stock '
                    'report %s.', report.name))
        return True
