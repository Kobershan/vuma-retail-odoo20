# -*- coding: utf-8 -*-
"""One till, one basket, one total -- and one sale per company at the end.

The mixed basket is split **after** the payload has been applied and the
payments have been recorded, inside ``_process_saved_order``, so every
path that can produce a paid order (a fresh checkout, a reopened draft,
a tip added later) goes through exactly the same code:

1. every line is tagged with the company whose stock it draws from
   (``_vuma_apply_source_companies``);
2. if the basket really is mixed, the foreign lines move onto a brand new
   ``pos.order`` of the other company inside the same session
   (``_vuma_split_off_other_company``) and the tenders are split so each
   order is paid exactly in full -- the till's order keeps every cent of
   change it has to hand back;
3. if the basket only holds the other company's goods, the order itself
   changes hands instead (``_vuma_take_over_other_company``), because a
   second slip would only repeat the first;
4. both orders are invoiced in one pass, each in its own company with its
   own sale journal and its own cash/bank settlement, so the session
   statement still only ever holds the till company's money.

The client keeps its own order (same uuid, same record): the sibling is
handed back by ``read_pos_data`` and both slips are printed from
``get_vuma_till_slips``.
"""
import logging
from uuid import uuid4

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_is_zero

_logger = logging.getLogger(__name__)


class PosOrder(models.Model):
    _inherit = 'pos.order'

    vuma_mixed_split = fields.Boolean(
        string='Mixed Basket Split',
        default=False,
        copy=False,
        readonly=True,
        help="Set on both orders created from one mixed basket: the till "
             "company's order and the order carrying the other company's "
             "goods.",
    )
    vuma_split_group = fields.Char(
        string='Mixed Basket Group',
        index=True,
        copy=False,
        readonly=True,
        help="Shared key of the two orders of one basket -- the uuid of the "
             "till company's order. Used to fetch both till slips.",
    )

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def _process_saved_order(self, draft):
        """Split a paid mixed basket into one order per company.

        This runs before the regular bookkeeping of the order so that both
        halves are priced and paid exactly before either is invoiced.
        """
        self.ensure_one()
        if (not draft
                and self.state != 'cancel'
                and not self.env.context.get('vuma_split_processed')
                and self.config_id.vuma_mixed_basket):
            self._vuma_prepare_mixed_basket(draft)
        return super()._process_saved_order(draft)

    def _vuma_prepare_mixed_basket(self, draft):
        """Tag the lines with their stock source, then split or convert."""
        self.ensure_one()
        self._vuma_apply_source_companies()
        if self._vuma_is_mixed_order():
            # Both halves are invoiced in this same pass, one per company.
            self._vuma_ensure_invoicing()
            self._vuma_split_off_other_company(draft)
        elif self._vuma_is_fully_foreign_order():
            # Nothing of the till's own company: there would be nothing to
            # put on a second slip, so the sale is simply booked elsewhere.
            company = self.lines.vuma_source_company_id[:1]
            self._vuma_check_pos_company_access(company)
            self._vuma_ensure_invoicing(company)
            self._vuma_take_over_other_company(company)

    # ------------------------------------------------------------------
    # Stock source resolution
    # ------------------------------------------------------------------
    def _vuma_apply_source_companies(self):
        """Tag every line with the company whose stock it draws from.

        One batched quant search for the whole basket: the answer comes
        from the owning company of the product first, then from whichever
        trading company actually holds stock, then from the till.
        """
        lines = self.lines
        if not lines:
            return
        trading = self.env.user.sudo()._vuma_trading_companies()
        till_company = self.company_id
        holders = {}
        products = lines.product_id
        if products:
            quants = self.env['stock.quant'].sudo().search([
                ('product_id', 'in', products.ids),
                ('quantity', '>', 0),
                ('location_id.usage', 'in', ('internal', 'view')),
            ])
            for quant in quants:
                if not quant.company_id:
                    continue
                holders.setdefault(quant.product_id, self.env['res.company'].sudo())
                holders[quant.product_id] |= quant.company_id
        for line in lines:
            company = line._vuma_pos_source_company(
                trading, till_company, holders.get(line.product_id))
            if line.vuma_source_company_id != company:
                line.vuma_source_company_id = company

    def _vuma_is_mixed_order(self):
        """True when the basket holds the till's goods *and* someone else's."""
        self.ensure_one()
        till_company = self.company_id
        foreign = {
            line.vuma_source_company_id
            for line in self.lines
            if line.vuma_source_company_id and line.vuma_source_company_id != till_company
        }
        if not foreign:
            return False
        return any(
            (line.vuma_source_company_id or till_company) == till_company
            for line in self.lines
        )

    def _vuma_is_fully_foreign_order(self):
        """True when *every* line belongs to one other company."""
        self.ensure_one()
        till_company = self.company_id
        foreign = {
            line.vuma_source_company_id
            for line in self.lines
            if line.vuma_source_company_id and line.vuma_source_company_id != till_company
        }
        if len(foreign) != 1:
            return False
        return not any(
            (line.vuma_source_company_id or till_company) == till_company
            for line in self.lines
        )

    # ------------------------------------------------------------------
    # Invoicing prerequisites
    # ------------------------------------------------------------------
    def _vuma_ensure_invoicing(self, company=None):
        """Guarantee this order can be invoiced in ``company``.

        A mixed basket is always invoiced -- once per company -- so the
        journal, the customer and that company's receivable account have to
        exist before the split starts, never halfway through it.
        """
        self.ensure_one()
        company = company or self.company_id
        config = self.config_id
        if not config.journal_id:
            raise UserError(_(
                "Set an Invoice Journal on '%(config)s' before selling mixed "
                "baskets: each company's half of the basket is invoiced on "
                "its own.", config=config.display_name,
            ))
        if not self.partner_id:
            partner = config.default_partner_id
            if not partner:
                raise UserError(_(
                    "Every mixed basket sale is invoiced, so this till needs "
                    "a customer. Pick one on the order, or set a Default "
                    "Customer on '%(config)s'.", config=config.display_name,
                ))
            self.partner_id = partner
        self.to_invoice = True
        self._vuma_ensure_receivable_account(company)

    def _vuma_ensure_receivable_account(self, company):
        """Give the invoice customer a receivable account in ``company``."""
        self.ensure_one()
        partner = self.partner_id.sudo().with_company(company)
        if partner.property_account_receivable_id:
            return
        account = company.account_default_pos_receivable_account_id
        if not account:
            account = self.env['account.account'].sudo().with_company(company).search([
                ('account_type', '=', 'asset_receivable'),
                ('company_ids', 'in', company.ids),
                ('deprecated', '=', False),
            ], order='code', limit=1)
        if not account:
            raise UserError(_(
                "No receivable account on %(company)s: create one before "
                "selling its goods at this till.", company=company.display_name,
            ))
        partner.property_account_receivable_id = account

    def _vuma_check_pos_company_access(self, company):
        """Refuse to book goods in a company the cashier may not work with.

        Odoo's usual scope guard compares against the *active* companies,
        but the POS controller pins them to the till's company, so the
        user's own company membership is the meaningful boundary here. It
        is also the hard limit: without the company in ``company_ids`` the
        ORM refuses a context that mentions it, so the check fails early
        and clearly instead of halfway through the sale.
        """
        if not company:
            return
        if company in self.env.user.company_ids:
            return
        raise UserError(_(
            "Your account cannot sell %(company)s' goods at this till. Ask "
            "an administrator to add %(company)s to your allowed companies.",
            company=company.display_name,
        ))

    # ------------------------------------------------------------------
    # The split
    # ------------------------------------------------------------------
    def _vuma_split_off_other_company(self, draft):
        """Move the foreign lines onto their own order and split the money.

        The till company's order keeps ``self``, its uuid and therefore the
        client's record; the new order is processed right here so both
        halves are paid, invoiced and picked before this method returns.
        """
        self.ensure_one()
        till_company = self.company_id
        foreign_lines = self.lines.filtered(
            lambda line: line.vuma_source_company_id
            and line.vuma_source_company_id != till_company)
        companies = foreign_lines.vuma_source_company_id
        if len(companies) > 1:
            raise UserError(_(
                "This basket draws stock from %(count)d companies "
                "(%(companies)s). One mixed basket may only hold Trade Rite "
                "and Siyaya DC goods.",
                count=len(companies),
                companies=', '.join(companies.mapped('display_name')),
            ))
        other_company = companies[:1]
        self._vuma_check_pos_company_access(other_company)

        sibling = self.env['pos.order'].create({
            'session_id': self.session_id.id,
            'company_id': other_company.id,
            'partner_id': self.partner_id.id,
            'user_id': self.user_id.id,
            'date_order': self.date_order,
            'pricelist_id': self.pricelist_id.id,
            'fiscal_position_id': self.fiscal_position_id.id,
            'uuid': str(uuid4()),
            'amount_paid': 0.0,
            'amount_return': 0.0,
            'amount_total': 0.0,
            'amount_tax': 0.0,
        })
        sibling._ensure_access_token()
        foreign_lines.write({'order_id': sibling.id})

        # Price the foreign half first: the tenders are split against that
        # exact total, then both orders settle through the normal flow.
        sibling._vuma_ensure_invoicing()
        sibling._compute_prices()
        self._vuma_allocate_payments(sibling)

        split_vals = {
            'vuma_mixed_split': True,
            'vuma_split_group': self.uuid,
            'to_invoice': True,
        }
        self.write(split_vals)
        sibling.write(split_vals)

        sibling.with_context(vuma_split_processed=True)._process_saved_order(draft)
        return sibling

    def _vuma_take_over_other_company(self, company):
        """Book a wholly foreign basket on the company that owns the goods.

        No second order and no second slip: the record the cashier already
        knows simply changes hands, tenders and all.
        """
        self.ensure_one()
        if not company or company == self.company_id:
            return
        self._vuma_check_pos_company_access(company)
        self.write({'company_id': company.id})
        self._vuma_ensure_invoicing(company)
        self._vuma_remap_payments_to_company(company)

    def _vuma_remap_payments_to_company(self, company):
        """Point every tender -- change included -- at ``company``'s method."""
        self.ensure_one()
        Method = self.env['pos.payment.method']
        for payment in self.payment_ids:
            method = payment.payment_method_id
            if method.company_id == company:
                continue
            twin = Method._vuma_twin_method(method, company)
            if twin != method:
                payment.payment_method_id = twin

    def _vuma_allocate_payments(self, sibling):
        """Hand the other company's share of the tenders to its order.

        Each tender is split proportionally, then the largest share is
        corrected so the sibling receives *exactly* its own total: the
        till's order is left with everything else, change included, which
        is precisely what it must keep to stay paid to the cent.
        """
        self.ensure_one()
        currency = self.currency_id or self.session_id.currency_id
        rounding = currency.rounding
        tenders = self.payment_ids.filtered(lambda p: not p.is_change).sorted('id')
        target = currency.round(sibling.amount_total)
        if not tenders or float_is_zero(target, precision_rounding=rounding):
            return
        total_paid = currency.round(sum(tenders.mapped('amount')))
        if float_is_zero(total_paid, precision_rounding=rounding):
            return
        if abs(target) > abs(total_paid):
            # Not enough was handed over to cover both halves: keep the
            # money where it is and let the payment check report it.
            target = total_paid

        shares = [currency.round(payment.amount * target / total_paid)
                  for payment in tenders]
        difference = currency.round(target - sum(shares))
        if not float_is_zero(difference, precision_rounding=rounding):
            index = max(range(len(shares)), key=lambda i: abs(shares[i]))
            shares[index] = currency.round(shares[index] + difference)

        Method = self.env['pos.payment.method']
        for payment, share in zip(tenders, shares):
            if float_is_zero(share, precision_rounding=rounding):
                continue
            vals = {
                'name': payment.name,
                'pos_order_id': sibling.id,
                'amount': share,
                'payment_date': payment.payment_date,
                'payment_method_id': Method._vuma_twin_method(
                    payment.payment_method_id, sibling.company_id).id,
            }
            if payment.foreign_currency_id:
                vals['foreign_currency_id'] = payment.foreign_currency_id.id
                if payment.amount:
                    vals['amount_currency'] = currency.round(
                        payment.amount_currency * share / payment.amount)
            self.env['pos.payment'].sudo().create(vals)
            payment.amount = currency.round(payment.amount - share)

    # ------------------------------------------------------------------
    # Invoicing
    # ------------------------------------------------------------------
    def _prepare_invoice_vals(self):
        """Invoice the foreign half on the foreign company's sale journal."""
        self.ensure_one()
        if self.company_id == self.config_id.company_id:
            return super()._prepare_invoice_vals()
        company = self.company_id
        vals = super(PosOrder, self.with_company(company))._prepare_invoice_vals()
        journal = self.env['account.journal'].sudo().with_company(company).search([
            ('type', '=', 'sale'),
            ('company_id', '=', company.id),
        ], order='sequence, id', limit=1)
        if not journal:
            raise UserError(_(
                "No sales journal on %(company)s: create one before selling "
                "its goods at this till.", company=company.display_name,
            ))
        vals['journal_id'] = journal.id
        vals['company_id'] = company.id
        return vals

    def _generate_pos_order_invoice(self):
        """Post the foreign half's invoice and settle it in its own books.

        The session statement must only ever hold the till company's money,
        so the foreign half skips the core payment path (which always books
        cash on the session's bank account) and gets its own payments from
        its own journals instead.
        """
        self.ensure_one()
        if self.company_id == self.config_id.company_id:
            return super()._generate_pos_order_invoice()
        record = self.with_company(self.company_id).with_context(skip_payment=True)
        invoice = super(PosOrder, record)._generate_pos_order_invoice()
        record._vuma_settle_foreign_invoice(invoice)
        return invoice

    def _vuma_settle_foreign_invoice(self, invoice):
        """Create one payment per tender in the invoice's own company.

        Mirrors what the session closing does for the till company: an
        ``account.payment`` per payment method, posted and reconciled
        against the invoice's own receivable lines.
        """
        self.ensure_one()
        company = self.company_id
        partner = invoice.partner_id
        entries = self._prepare_account_move_line_data_for_payments(partner)
        payment_term_lines = invoice.line_ids.filtered(
            lambda line: line.display_type == 'payment_term')
        receivable_accounts = payment_term_lines.mapped('account_id')
        payment_lines = self.env['account.move.line'].sudo()
        Payment = self.env['account.payment'].sudo().with_company(company)

        for entry in entries:
            metadata = entry['metadata']
            method = metadata['payment_method_id']
            amount = metadata['amount']
            if float_is_zero(amount, precision_rounding=invoice.currency_id.rounding):
                continue
            if method.type == 'pay_later' or not method.journal_id:
                # Nothing was handed over: the invoice stays open for it.
                continue
            journal = method.journal_id
            if journal.company_id != company:
                raise UserError(_(
                    "Payment method '%(method)s' belongs to %(wrong)s but "
                    "this sale is booked on %(company)s.",
                    method=method.display_name,
                    wrong=journal.company_id.display_name,
                    company=company.display_name,
                ))
            inbound = amount > 0
            method_line = (
                journal.inbound_payment_method_line_ids if inbound
                else journal.outbound_payment_method_line_ids)[:1]
            payment = Payment.create({
                'date': invoice.invoice_date or fields.Date.context_today(self),
                'partner_id': partner.id,
                'partner_type': 'customer',
                'journal_id': journal.id,
                'payment_method_line_id': method_line.id,
                'payment_type': 'inbound' if inbound else 'outbound',
                'amount': abs(amount),
                'currency_id': invoice.currency_id.id,
                'company_id': company.id,
                'memo': invoice.name,
            })
            payment.action_post()
            payment_lines |= payment.move_id.line_ids.filtered(
                lambda line: line.account_id in receivable_accounts and not line.reconciled)

        (payment_term_lines | payment_lines).filtered(
            lambda line: not line.reconciled
        ).with_context(skip_invoice_sync=True).reconcile()

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------
    def _create_order_picking(self):
        """Deliver the foreign half from its own company's warehouse."""
        if self.company_id == self.config_id.company_id:
            return super()._create_order_picking()
        self.ensure_one()

        def _create_pickings_from_order_lines():
            company = self.company_id
            picking_type = self._vuma_company_picking_type(company)
            destination_id = picking_type.default_location_dest_id.id
            partner = self.partner_id.with_company(company)
            if partner.property_stock_customer:
                destination_id = partner.property_stock_customer.id
            pickings = self.env['stock.picking'].sudo().with_company(
                company)._create_picking_from_pos_order_lines(
                    destination_id, self.lines, picking_type, self.partner_id)
            pickings.write({
                'pos_session_id': self.session_id.id,
                'pos_order_id': self.id,
                'origin': self.name,
            })
            return pickings

        if self.picking_ids:
            return
        if self.shipping_date:
            if self.is_refund and self.refunded_order_id:
                _create_pickings_from_order_lines()
            else:
                self.sudo().lines._launch_stock_rule_from_pos_order_lines()
        else:
            if self._should_create_picking_real_time():
                pickings = _create_pickings_from_order_lines()
                pickings.backorder_ids.write({
                    'pos_session_id': self.session_id.id,
                    'pos_order_id': self.id,
                    'origin': self.name,
                })

    def _vuma_company_picking_type(self, company):
        """The Point of Sale operation type of ``company``'s own warehouse."""
        warehouse = self.env['stock.warehouse'].sudo().with_company(company).search(
            [('company_id', '=', company.id)], order='sequence, id', limit=1)
        if not warehouse:
            raise UserError(_(
                "No warehouse on %(company)s: create one before selling its "
                "goods at this till.", company=company.display_name,
            ))
        if not warehouse.pos_type_id:
            warehouse.sudo()._create_missing_pos_picking_types()
            warehouse.invalidate_recordset(['pos_type_id'])
        if not warehouse.pos_type_id:
            raise UserError(_(
                "No Point of Sale operation type on %(company)s's warehouse.",
                company=company.display_name,
            ))
        return warehouse.pos_type_id

    # ------------------------------------------------------------------
    # Data handed back to the browser
    # ------------------------------------------------------------------
    @api.model
    def sync_from_ui(self, orders):
        """Validate baskets in a context where both companies are visible.

        The split creates the other company's order, lines and payments
        right here, and the multi-company record rules would refuse every
        one of them while the till's context only holds its own company.
        """
        config = False
        if orders:
            config_id = orders[0].get('config_id') or self.env.context.get('config_id')
            if config_id:
                config = self.env['pos.config'].browse(config_id)
        if config and config.vuma_mixed_basket:
            self._vuma_refuse_foreign_payload(orders)
            self = self.with_context(config._vuma_company_context())
        return super().sync_from_ui(orders)

    @api.model
    def _vuma_refuse_foreign_payload(self, orders):
        """Refuse a basket carrying goods of a company the cashier may not sell.

        The product record rules would otherwise raise a bare
        ``AccessError`` halfway through validation, so the goods' owning
        company is read with ``sudo`` and turned into a clear message
        before anything is booked. Baskets within the cashier's own
        companies pass untouched.
        """
        product_ids = set()
        for order in orders or []:
            data = order.get('data') or order
            for line in data.get('lines') or []:
                if isinstance(line, dict):
                    vals = line
                elif isinstance(line, (list, tuple)) and len(line) > 2 \
                        and isinstance(line[2], dict):
                    vals = line[2]
                else:
                    continue
                if vals.get('product_id'):
                    product_ids.add(vals['product_id'])
        if not product_ids:
            return
        user_companies = self.env.user.company_ids
        products = self.env['product.product'].sudo().browse(sorted(product_ids))
        foreign = products.filtered(
            lambda product: product.company_id
            and product.company_id not in user_companies,
        )
        if foreign:
            raise UserError(_(
                "Your account cannot sell %(company)s' goods at this till. Ask "
                "an administrator to add %(company)s to your allowed companies.",
                company=foreign[0].company_id.display_name,
            ))

    def read_pos_data(self, data, config):
        """Hand back the sibling order of a mixed basket as well.

        ``sync_from_ui`` and every later reload only know about the order
        the browser asked for; without this the client would keep the other
        company's lines hanging on the till company's order.
        """
        orders = self
        mixed = self.filtered('vuma_mixed_split')
        if mixed:
            siblings = self.sudo().search([
                ('vuma_split_group', 'in', mixed.mapped('uuid')),
                ('id', 'not in', self.ids),
            ])
            if siblings:
                orders = self.browse(self.ids + siblings.ids)
        if config and config.vuma_mixed_basket:
            return super(PosOrder, orders.with_context(
                config._vuma_company_context())).read_pos_data(data, config)
        return super(PosOrder, orders).read_pos_data(data, config)

    def action_pos_order_cancel(self):
        """Cancelling one half of a basket cancels the other half too."""
        order_ids = self.env.context.get('active_ids') or self.ids
        orders = self.browse(order_ids)
        mixed = orders.filtered('vuma_mixed_split')
        if mixed:
            siblings = self.sudo().search([
                ('vuma_split_group', 'in', mixed.mapped('uuid')),
                ('id', 'not in', orders.ids),
            ])
            if siblings:
                siblings.write({
                    'state': 'cancel',
                    'date_order': fields.Datetime.now(),
                })
                siblings._post_cancel_message()
        return super().action_pos_order_cancel()

    # ------------------------------------------------------------------
    # Till slips
    # ------------------------------------------------------------------
    def _vuma_split_orders(self):
        """Both company orders of this basket (just this one if not split)."""
        self.ensure_one()
        if not self.vuma_mixed_split:
            return self
        group = self.vuma_split_group or self.uuid
        orders = self.sudo().search([('vuma_split_group', '=', group)])
        return orders | self

    @api.model
    def get_vuma_till_slips(self, order_id, basic=False):
        """Receipt data for every company slip of one mixed basket.

        The basket lives on two orders, so the till prints two slips from a
        single checkout: the till company's slip first, then the other
        company's.
        """
        order = self.browse(order_id).exists()
        if not order:
            return []
        user = self.env.user
        if not user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only a Point of Sale user can print till slips."))
        if not (user._vuma_testing_access()
                or order.config_id.company_id in user.company_ids):
            raise AccessError(_(
                "You cannot print the till slips of '%(order)s'.",
                order=order.display_name,
            ))
        group = order._vuma_split_orders()
        primary_uuid = order.vuma_split_group or order.uuid
        ordered = group.sorted(key=lambda o: (o.uuid != primary_uuid, o.id))
        return [
            slip.sudo().with_company(slip.company_id).order_receipt_generate_data(
                basic_receipt=basic)
            for slip in ordered
        ]

    def order_receipt_generate_data(self, basic_receipt=False):
        """Tell each slip which of the two it is, and what the basket cost."""
        data = super().order_receipt_generate_data(basic_receipt)
        if not self.vuma_mixed_split:
            return data
        group = self._vuma_split_orders()
        primary_uuid = self.vuma_split_group or self.uuid
        ordered = group.sorted(key=lambda o: (o.uuid != primary_uuid, o.id))
        slip_number = next(
            (index for index, slip in enumerate(ordered, start=1)
             if slip.id == self.id),
            1,
        )
        other = group - self
        data['extra_data'].update({
            'vuma_slip_number': slip_number,
            'vuma_slip_count': len(group),
            'vuma_combined_total': self._order_receipt_format_currency(
                sum(group.mapped('amount_total'))),
            'vuma_other_slip_reference': other[:1].pos_reference or '',
            'vuma_company_address': self._vuma_company_address(),
        })
        return data

    def _vuma_company_address(self):
        """One line of address, the way a till slip wants it."""
        self.ensure_one()
        partner = self.company_id.sudo().partner_id
        return ', '.join(part for part in (
            partner.street,
            partner.street2,
            partner.city,
            partner.zip,
            partner.country_id.name,
        ) if part)
