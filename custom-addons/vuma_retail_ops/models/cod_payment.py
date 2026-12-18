# -*- coding: utf-8 -*-
"""Per-line COD / Account pricing, cash COD offset and delivery gating.

A customer may buy some lines on their account and pay cash (COD) for other
lines on the same quotation and invoice.  Each sale and invoice line records
its ``vuma_price_mode``.  The invoice totals show how much is COD and how much
is account, and the cash office can offset the COD portion with a cash receipt
on the invoice.  Until COD is paid, the delivery cannot be validated; an
alternative is to remove the unpaid COD lines from the invoice (and cancel
their stock moves) so only the account items are sent.
"""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .access_control import vuma_require


PRICE_MODE_SELECTION = [
    ('account', 'Account'),
    ('cod', 'COD (Cash)'),
]


class SaleOrderLinePriceMode(models.Model):
    _inherit = 'sale.order.line'

    vuma_price_mode = fields.Selection(
        PRICE_MODE_SELECTION, string='Pricing / Payment Mode',
        default='account', required=True,
        help='Account lines are billed on the customer account; COD lines are '
             'priced on the cash price list and must be paid before delivery.')
    vuma_price_list_id = fields.Many2one(
        'vuma.price.list', string='Used Price List', ondelete='set null',
        copy=True,
        help='Exact price list used for this line, for example COD Price '
             'List or Account Price List.')
    vuma_cod_removed = fields.Boolean(
        string='COD Removed', default=False, copy=False,
        help='Set when an unpaid COD line was removed from the invoice and '
             'must not be delivered.')

    def _prepare_invoice_line(self, **optional_values):
        res = super()._prepare_invoice_line(**optional_values)
        res['vuma_price_mode'] = self.vuma_price_mode or 'account'
        if self.vuma_price_list_id:
            res['vuma_price_list_id'] = self.vuma_price_list_id.id
        return res

    @api.onchange('vuma_price_mode')
    def _onchange_vuma_price_mode_price(self):
        # Mode switches are resolved by the UI/API when a price list is
        # selected; keep the hook so existing extensions can override it.
        return True

    def action_vuma_remove_cod_line(self):
        for line in self:
            line.vuma_cod_removed = True
        return True


class SaleOrderPriceMode(models.Model):
    _inherit = 'sale.order'

    vuma_cod_amount = fields.Monetary(
        string='COD Amount', compute='_compute_vuma_price_mode_totals',
        currency_field='currency_id',
        help='Tax-inclusive value of COD-priced lines on this quotation.')
    vuma_account_amount = fields.Monetary(
        string='Account Amount', compute='_compute_vuma_price_mode_totals',
        currency_field='currency_id',
        help='Tax-inclusive value of account-priced lines on this quotation.')

    @api.depends('order_line.price_total', 'order_line.vuma_price_mode',
                 'order_line.vuma_cod_removed')
    def _compute_vuma_price_mode_totals(self):
        for order in self:
            cod = sum(order.order_line.filtered(
                lambda l: l.product_id and not l.vuma_cod_removed
                and l.vuma_price_mode == 'cod').mapped('price_total'))
            account = sum(order.order_line.filtered(
                lambda l: l.product_id and not l.vuma_cod_removed
                and l.vuma_price_mode != 'cod').mapped('price_total'))
            order.vuma_cod_amount = cod
            order.vuma_account_amount = account

    def action_vuma_remove_unpaid_cod_lines(self):
        seen = self.env['account.move']
        for order in self:
            invoices = order.invoice_ids.filtered(
                lambda m: m.move_type == 'out_invoice' and m.state != 'cancel')
            if invoices:
                invoices.action_vuma_remove_cod_lines()
                seen |= invoices
            else:
                lines = order.order_line.filtered(
                    lambda l: l.product_id and l.vuma_price_mode == 'cod'
                    and not l.vuma_cod_removed)
                lines.write({'vuma_cod_removed': True})
                order._vuma_cancel_cod_picking_moves(lines)
        return True

    def _vuma_cancel_cod_picking_moves(self, sale_lines):
        self.ensure_one()
        if not sale_lines:
            return True
        self.env['stock.picking']._vuma_cancel_moves_for_sale_lines(sale_lines)
        return True


class AccountMoveLinePriceMode(models.Model):
    _inherit = 'account.move.line'

    vuma_price_mode = fields.Selection(
        PRICE_MODE_SELECTION, string='Pricing / Payment Mode',
        default='account', required=True,
        help='Whether this invoice line was priced on the COD (cash) list or '
             'the Account list.')
    vuma_price_list_id = fields.Many2one(
        'vuma.price.list', string='Used Price List', ondelete='set null',
        copy=False)


class AccountMovePriceMode(models.Model):
    _inherit = 'account.move'

    vuma_cod_amount = fields.Monetary(
        string='COD Amount', compute='_compute_vuma_price_mode_totals',
        store=True, currency_field='currency_id')
    vuma_account_amount = fields.Monetary(
        string='Account Amount', compute='_compute_vuma_price_mode_totals',
        store=True, currency_field='currency_id')
    vuma_cod_offset_done = fields.Boolean(
        string='COD Offset by Cash', default=False, copy=False, readonly=True)
    vuma_cod_removed = fields.Boolean(
        string='Unpaid COD Removed', default=False, copy=False, readonly=True,
        tracking=True)
    vuma_cod_paid = fields.Boolean(
        string='COD Paid', compute='_compute_vuma_cod_paid_state', store=True)
    vuma_cod_outstanding = fields.Monetary(
        string='COD Outstanding', compute='_compute_vuma_cod_paid_state',
        store=True, currency_field='currency_id')
    vuma_cod_cash_receipt_id = fields.Many2one(
        'vuma.cash.receipt', string='COD Cash Receipt', readonly=True,
        copy=False, ondelete='set null')
    vuma_cod_cash_payment_id = fields.Many2one(
        'account.payment', string='COD Cash Payment', readonly=True,
        copy=False, ondelete='set null')
    vuma_cod_offset_journal_id = fields.Many2one(
        'account.journal', string='COD Cash Journal', copy=False,
        domain="[('type', 'in', ('cash', 'bank')), ('company_id', '=', company_id)]",
        help='Journal used for the cash payment when offsetting the COD '
             'portion of this invoice.')

    @api.depends('move_type', 'invoice_line_ids.price_total',
                 'invoice_line_ids.vuma_price_mode',
                 'invoice_line_ids.display_type', 'vuma_cod_removed')
    def _compute_vuma_price_mode_totals(self):
        for move in self:
            lines = move.invoice_line_ids.filtered(
                lambda l: l.display_type == 'product')
            if move.move_type != 'out_invoice':
                move.vuma_cod_amount = 0.0
                move.vuma_account_amount = 0.0
                continue
            cod = sum(lines.filtered(
                lambda l: l.vuma_price_mode == 'cod').mapped('price_total'))
            account = sum(lines.filtered(
                lambda l: l.vuma_price_mode != 'cod').mapped('price_total'))
            if move.vuma_cod_removed:
                # The COD lines were credited/removed: nothing remains to
                # collect as COD even if the original posted lines are kept.
                cod = 0.0
            move.vuma_cod_amount = cod
            move.vuma_account_amount = account

    @api.depends('vuma_cod_amount', 'vuma_cod_offset_done', 'vuma_cod_removed',
                 'payment_state', 'state', 'amount_residual')
    def _compute_vuma_cod_paid_state(self):
        for move in self:
            cod = move.vuma_cod_amount or 0.0
            if cod <= 0.0:
                move.vuma_cod_paid = False
                move.vuma_cod_outstanding = 0.0
                continue
            fully_paid = move.payment_state in ('paid', 'in_payment') or (
                move.state == 'posted' and (move.amount_residual or 0.0) <= 0.005)
            move.vuma_cod_paid = bool(move.vuma_cod_offset_done or fully_paid)
            if move.vuma_cod_removed:
                move.vuma_cod_outstanding = 0.0
            elif move.vuma_cod_paid:
                move.vuma_cod_outstanding = 0.0
            else:
                move.vuma_cod_outstanding = cod

    # ------------------------------------------------------------- cash offset
    def _vuma_cod_cash_journal(self, journal=None):
        self.ensure_one()
        if journal:
            return journal
        journal = self.vuma_cod_offset_journal_id \
            or self.env.context.get('vuma_cod_journal_id')
        if isinstance(journal, int):
            journal = self.env['account.journal'].browse(journal)
        if journal:
            return journal
        Journal = self.env['account.journal'].with_company(self.company_id)
        candidates = Journal.search([
            ('company_id', '=', self.company_id.id),
            ('type', 'in', ('cash', 'bank')),
        ], order='id')
        candidates = candidates.sorted(
            lambda journal: (0 if journal.type == 'cash' else 1, journal.id))
        for candidate in candidates:
            if candidate._get_available_payment_method_lines('inbound'):
                return candidate
        raise UserError(_(
            'No cash or bank journal with an inbound payment method is '
            'configured for %s.', self.company_id.display_name))

    def action_vuma_offset_cod_cash(self, journal_id=None):
        """Record a cash payment that settles the COD portion of invoices."""
        if not self:
            return True
        journals = {}
        processed = self.env['account.move']
        for move in self:
            if move.move_type != 'out_invoice':
                raise UserError(_(
                    'COD cash offset only applies to customer invoices.'))
            if move.state == 'draft':
                raise UserError(_(
                    'Post invoice %s before recording the COD cash payment.',
                    move.display_name))
            if not (move.vuma_cod_amount or 0.0):
                continue
            if (move.vuma_cod_outstanding or 0.0) <= 0.005:
                continue
            if move.vuma_cod_removed:
                continue
            journal = move._vuma_cod_cash_journal(
                self.env['account.journal'].browse(journal_id)
                if journal_id else None)
            method_lines = journal._get_available_payment_method_lines(
                'inbound')
            if not method_lines:
                raise UserError(_(
                    'Journal %s has no inbound payment method.',
                    journal.display_name))
            Receipt = self.env['vuma.cash.receipt'].with_company(
                move.company_id)
            receipt = Receipt.create({
                'receipt_type': 'customer',
                'partner_id': move.partner_id.id,
                'employee_id': self.env.user.id,
                'received_by_id': self.env.user.id,
                'amount': move.vuma_cod_outstanding,
                'journal_id': journal.id,
                'payment_method_line_id': method_lines[:1].id,
                'invoice_ids': [Command.set(move.ids)],
                'reference': _('COD cash offset %s', move.name or move.id),
                'notes': _(
                    'Cash payment offsetting the COD portion of invoice %s.',
                    move.display_name),
                'date': fields.Date.context_today(self),
            })
            receipt.action_post()
            payment = receipt.payment_id or receipt.payment_ids[:1]
            move.sudo().write({
                'vuma_cod_offset_done': True,
                'vuma_cod_cash_receipt_id': receipt.id,
                'vuma_cod_cash_payment_id': payment.id or False,
                'vuma_cod_offset_journal_id': journal.id,
            })
            move.message_post(body=_(
                'COD portion of %(amount).2f offset by cash receipt %(receipt)s.',
                amount=move.vuma_cod_amount, receipt=receipt.name))
            processed |= move
        if self and not processed and all(
                m.vuma_cod_amount and not m.vuma_cod_removed for m in self):
            # Calling the action when everything is already settled is a
            # harmless no-op (idempotent button press).
            return True
        return True

    def action_vuma_pay_cod_cash(self):
        return self.action_vuma_offset_cod_cash()

    def action_vuma_register_cod_payment(self):
        return self.action_vuma_offset_cod_cash()

    def action_offset_cod_cash(self):
        return self.action_vuma_offset_cod_cash()

    def action_vuma_offset_cod(self, cash=True):
        """Offset the COD part; cash is currently the supported tender."""
        if not cash:
            raise UserError(_('Choose cash to offset COD on the invoice.'))
        return self.action_vuma_offset_cod_cash()

    # ---------------------------------------------------------- remove COD
    def _vuma_cancel_cod_picking_moves(self, sale_lines):
        self.env['stock.picking']._vuma_cancel_moves_for_sale_lines(sale_lines)

    def _vuma_refund_cod_lines(self, cod_lines):
        """Posted invoice: issue a credit note for just the COD lines."""
        self.ensure_one()
        today = fields.Date.context_today(self)
        refund = self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'out_refund',
            'partner_id': self.partner_id.id,
            'company_id': self.company_id.id,
            'journal_id': self.journal_id.id,
            'invoice_date': today,
            'date': today,
            'invoice_origin': self.name,
            'reversed_entry_id': self.id,
            'ref': _('Unpaid COD removed from %s', self.name or ''),
            'invoice_line_ids': [Command.create({
                'product_id': line.product_id.id,
                'name': _('Removed unpaid COD: %s', line.name or ''),
                'quantity': line.quantity,
                'product_uom_id': line.product_uom_id.id,
                'price_unit': line.price_unit,
                'discount': line.discount,
                'account_id': line.account_id.id,
                'tax_ids': [Command.set(line.tax_ids.ids)],
                'vuma_price_mode': 'cod',
            }) for line in cod_lines],
        })
        if refund:
            refund.action_post()
            try:
                receivable = (
                    refund.line_ids + self.line_ids).filtered(
                        lambda l: l.account_id.account_type ==
                        'asset_receivable' and not l.reconciled
                        and l.display_type == 'payment_term')
                if receivable:
                    receivable.reconcile()
            except Exception:
                # Delivery gating uses vuma_cod_removed/outstanding and does
                # not depend on the reconciliation succeeding here.
                pass
        return refund

    def action_vuma_remove_cod_lines(self):
        """Remove unpaid COD from the invoice and stop those goods shipping."""
        for move in self:
            if move.move_type != 'out_invoice':
                raise UserError(_(
                    'Unpaid COD can only be removed from customer invoices.'))
            if move.vuma_cod_offset_done:
                raise UserError(_(
                    'The COD on invoice %s is already paid; it cannot be '
                    'removed.', move.display_name))
            if move.vuma_cod_removed:
                continue
            cod_lines = move.invoice_line_ids.filtered(
                lambda l: l.display_type == 'product'
                and l.vuma_price_mode == 'cod')
            if not cod_lines:
                # Account-only invoice: nothing to remove.
                continue
            sale_lines = cod_lines.sale_line_ids
            if move.state == 'draft':
                cod_lines.unlink()
            else:
                move._vuma_refund_cod_lines(cod_lines)
            sale_lines.write({'vuma_cod_removed': True})
            move._vuma_cancel_cod_picking_moves(sale_lines)
            move.sudo().write({'vuma_cod_removed': True})
            move.message_post(body=_(
                'Unpaid COD lines were removed from invoice %s. Only account '
                'items remain to be delivered.', move.display_name))
        return True

    def action_vuma_remove_unpaid_cod(self):
        return self.action_vuma_remove_cod_lines()

    def action_vuma_remove_cod_from_invoice(self):
        return self.action_vuma_remove_cod_lines()

    def action_vuma_remove_cod_and_send_rest(self):
        return self.action_vuma_remove_cod_lines()


class StockPickingCODGating(models.Model):
    _inherit = 'stock.picking'

    def _vuma_cancel_moves_for_sale_lines(self, sale_lines):
        """Cancel stock moves belonging to removed unpaid COD sale lines."""
        if not sale_lines:
            return True
        pickings = self.search([
            ('sale_id', 'in', sale_lines.mapped('order_id').ids),
            ('state', 'not in', ('done', 'cancel')),
        ])
        for picking in pickings:
            moves = picking.move_ids.filtered(
                lambda m: m.sale_line_id in sale_lines
                and m.state not in ('done', 'cancel'))
            for move in moves:
                try:
                    move._do_unreserve()
                except Exception:
                    pass
                try:
                    move._action_cancel()
                except Exception:
                    try:
                        move.write({'state': 'cancel'})
                    except Exception:
                        pass
        return True

    def _vuma_unpaid_cod_blockers(self):
        """Return human-readable reasons this picking has unpaid COD items."""
        blockers = []
        MoveLine = self.env['account.move.line'].sudo()
        for picking in self:
            orders = picking.sale_id | picking.move_ids.sale_line_id.order_id
            orders = orders.filtered(lambda o: o.exists())
            for order in orders:
                sale_lines = order.order_line.filtered(
                    lambda l: l.product_id and not l.vuma_cod_removed
                    and l.vuma_price_mode == 'cod')
                for line in sale_lines:
                    inv_lines = MoveLine.search([
                        ('sale_line_ids', 'in', line.ids),
                        ('move_id.move_type', '=', 'out_invoice'),
                        ('move_id.state', '!=', 'cancel'),
                        ('display_type', '=', 'product'),
                    ])
                    invoices = inv_lines.mapped('move_id')
                    # An invoice can have its COD lines removed (flag) and
                    # then the sale-line flag is also set; ignore cancelled or
                    # fully removed invoice remnants.
                    invoices = invoices.filtered(lambda m: not m.vuma_cod_removed)
                    if not invoices:
                        # No invoice exists yet: COD has not been paid, so
                        # nothing (not even account items) may be sent.
                        order_invoices = order.invoice_ids.filtered(
                            lambda m: m.move_type == 'out_invoice'
                            and m.state != 'cancel')
                        if order_invoices and all(
                                m.vuma_cod_removed for m in order_invoices):
                            continue
                        blockers.append(_(
                            '%(product)s is COD on order %(order)s and has '
                            'no paid COD invoice.',
                            product=line.product_id.display_name,
                            order=order.name or order.id))
                        continue
                    unpaid = invoices.filtered(
                        lambda m: not m.vuma_cod_removed
                        and (m.vuma_cod_outstanding or 0.0) > 0.005
                        and not m.vuma_cod_paid)
                    if unpaid:
                        blockers.append(_(
                            '%(product)s has unpaid COD of %(amount).2f on '
                            'invoice(s) %(invoices)s.',
                            product=line.product_id.display_name,
                            amount=sum(unpaid.mapped('vuma_cod_outstanding')),
                            invoices=', '.join(unpaid.mapped('name'))))
        return blockers

    def button_validate(self):
        require_cod = self.env['ir.config_parameter'].sudo().get_str(
            'vuma_retail_ops.require_cod_before_delivery', '1')
        if require_cod != '0' and not self.env.context.get(
                'vuma_skip_cod_check'):
            blockers = self._vuma_unpaid_cod_blockers()
            if blockers:
                raise UserError(_(
                    'This delivery contains unpaid COD items. Offset the COD '
                    'by cash on the invoice, or remove the unpaid COD lines '
                    'from the invoice and send only the account items:\n\n%s',
                    '\n'.join('  - %s' % blocker for blocker in blockers)))
        return super().button_validate()
