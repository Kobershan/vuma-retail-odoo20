# -*- coding: utf-8 -*-
"""Creditor profiles, supplier rebates/discounts and account reconciliation.

Creditors are the mirror image of customers:

* the credit limit on a supplier is the limit *they* give *us*, not a
  customer credit limit;
* a supplier is either a direct supplier or buys through a buying group, so
  purchases can be reported separately;
* rebates and discounts received from suppliers are configured per supplier
  with a percentage and a late-payment rule (settlement discounts normally
  fall away when paid late, while trade discounts and distribution
  allowances are normally still honoured);
* a reconciliation report can be printed at any time showing outstanding
  invoices, payments made, discounts/rebates due, and the amount to pay with
  and without considering those discounts.
"""
from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError

SUPPLIER_DISCOUNT_TYPES = [
    ('trade', 'Trade Discount'),
    ('distribution', 'Distribution Allowance'),
    ('settlement', 'Settlement Discount'),
    ('volume', 'Volume Rebate'),
    ('growth', 'Growth Rebate'),
    ('marketing', 'Marketing Rebate'),
    ('other', 'Other'),
]

# These are normally settled at payment time and are lost when payment is
# late.  Trade discounts, distribution allowances and volume/growth/marketing
# rebates are normally still honoured.
REVOKED_IF_LATE_BY_DEFAULT = {'settlement'}

LATE_POLICY_SELECTION = [
    ('option', 'Follow Each Discount Option'),
    ('honour_all', 'Honour All Discounts Even If Paid Late'),
    ('revoke_all', 'Revoke All Discounts If Paid Late'),
]

DISCOUNT_APPLIES_TO = [
    ('outstanding', 'Outstanding Invoices'),
    ('purchases', 'Purchases in Period'),
]

DISCOUNT_SOURCES = [
    ('direct_supplier', 'Direct Supplier Agreement'),
    ('buying_group', 'Buying Group Negotiated'),
]

NEGOTIATION_LEVELS = [
    ('salesperson', 'Sales Person'),
    ('senior', 'Senior Management / Owner'),
    ('buying_group', 'Buying Group Committee'),
]


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_is_supplier = fields.Boolean(
        string='Is a Supplier', compute='_compute_vuma_is_supplier')
    vuma_supplier_type = fields.Selection(
        [('direct', 'Direct Supplier'), ('buying_group', 'Buying Group')],
        string='Supplier Type', default='direct',
        help="Whether we buy directly from this supplier or through a "
             "buying group. Purchases and rebates are reported separately "
             "for the two types.")
    vuma_buying_group_name = fields.Char(
        string='Buying Group',
        help="The buying group or buying organisation this supplier belongs "
             "to, when Supplier Type is Buying Group.")
    vuma_buying_group_since = fields.Date(
        string='Buying Group Member Since',
        help="When this supplier joined the buying group. Used as information "
             "on the profile; rebates are governed by their own valid-from and "
             "valid-to dates.")
    vuma_buying_group_removed_date = fields.Date(
        string='Removed From Buying Group On',
        help="The date the buying group removed this supplier from its list. "
             "Buying-group rebates and discounts fall away from this date and "
             "later purchases are reported as direct-supplier purchases.")
    vuma_buying_group_removal_reason = fields.Char(
        string='Removal Reason',
        help="For example: buying group disagreed on rebate terms and removed "
             "the supplier from its list.")
    vuma_supplier_credit_limit = fields.Monetary(
        string='Credit Limit With Supplier', currency_field='currency_id',
        help="The maximum credit this supplier extends to us. This is not "
             "the credit limit we extend to customers.")
    vuma_supplier_credit_terms_note = fields.Text(
        string='Supplier Credit Terms Notes',
        help="Any agreed credit terms, settlement arrangements or buying "
             "group credit arrangements with this supplier.")
    vuma_supplier_discount_ids = fields.One2many(
        'vuma.supplier.discount.option', 'partner_id',
        string='Rebates & Discounts')
    vuma_supplier_outstanding_balance = fields.Monetary(
        string='Outstanding Payable', currency_field='currency_id',
        compute='_compute_vuma_supplier_account')
    vuma_supplier_open_bill_count = fields.Integer(
        string='Open Bills', compute='_compute_vuma_supplier_account')
    vuma_supplier_credit_available = fields.Monetary(
        string='Credit Available With Supplier', currency_field='currency_id',
        compute='_compute_vuma_supplier_account')

    @api.depends_context('res_partner_search_mode', 'default_supplier_rank')
    @api.depends('supplier_rank')
    def _compute_vuma_is_supplier(self):
        search_mode = self.env.context.get('res_partner_search_mode')
        default_rank = self.env.context.get('default_supplier_rank')
        for partner in self:
            partner.vuma_is_supplier = bool(
                partner.supplier_rank
                or search_mode == 'supplier'
                or default_rank
            )

    def _vuma_supplier_partner_ids(self):
        self.ensure_one()
        commercial = self.commercial_partner_id or self
        return [commercial.id] + commercial.child_ids.ids

    def _vuma_is_buying_group_active_on(self, date):
        """Is this supplier in a buying group on the given date?"""
        self.ensure_one()
        partner = self.commercial_partner_id or self
        if partner.vuma_supplier_type != 'buying_group':
            return False
        removed = partner.vuma_buying_group_removed_date
        if not removed:
            return True
        if not date:
            date = fields.Date.context_today(self)
        return date <= removed

    def _vuma_supplier_type_on(self, date):
        """Return 'buying_group' or 'direct' for a purchase on ``date``.

        A supplier removed from a buying group remains historical buying-group
        purchases up to the removal date, then falls back to direct supplier.
        """
        self.ensure_one()
        partner = self.commercial_partner_id or self
        if partner.vuma_supplier_type == 'buying_group':
            if partner._vuma_is_buying_group_active_on(date):
                return 'buying_group'
        return 'direct'

    def action_vuma_remove_from_buying_group(self):
        """Record removal from the buying group and close its discounts.

        Buying-group options are not deleted: they end on the removal date so
        past reconciliation reports still show what was negotiated, while the
        account no longer receives those discounts after the removal date.
        """
        today = fields.Date.context_today(self)
        for partner in self:
            if partner.vuma_supplier_type != 'buying_group':
                raise ValidationError(_(
                    'Only a buying-group supplier can be removed from a '
                    'buying group.'))
            partner.write({
                'vuma_buying_group_removed_date': today,
            })
            options = partner.vuma_supplier_discount_ids.filtered(
                lambda option: option.active
                and option.source == 'buying_group')
            for option in options:
                if not option.date_end or option.date_end > today:
                    option.date_end = today
        return True

    def _compute_vuma_supplier_account(self):
        Move = self.env['account.move']
        companies = self.env.companies or self.env.company
        for partner in self:
            if not partner.id:
                partner.vuma_supplier_outstanding_balance = 0.0
                partner.vuma_supplier_open_bill_count = 0
                partner.vuma_supplier_credit_available = 0.0
                continue
            partner_ids = partner._vuma_supplier_partner_ids()
            moves = Move.search([
                ('partner_id', 'in', partner_ids),
                ('company_id', 'in', companies.ids),
                ('move_type', 'in', ('in_invoice', 'in_refund')),
                ('state', '=', 'posted'),
            ])
            payable = sum(-move.amount_residual_signed for move in moves)
            open_bills = moves.filtered(
                lambda move: move.move_type == 'in_invoice'
                and move.currency_id.compare_amounts(
                    move.amount_residual, 0.0) != 0)
            partner.vuma_supplier_outstanding_balance = payable
            partner.vuma_supplier_open_bill_count = len(open_bills)
            partner.vuma_supplier_credit_available = (
                (partner.vuma_supplier_credit_limit or 0.0) - payable)

    def action_vuma_open_creditor_reconciliation(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Account Reconciliation — %s', self.display_name),
            'res_model': 'vuma.creditor.reconciliation.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_partner_id': self.commercial_partner_id.id,
                'default_company_ids': [
                    Command.set((self.env.companies or self.env.company).ids)],
                'default_date_from': today.replace(month=1, day=1),
                'default_date_to': today,
            },
        }


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_supplier_late_discount_policy = fields.Selection(
        LATE_POLICY_SELECTION,
        string='Supplier Late-Payment Discount Policy',
        default='option', required=True,
        help="How supplier discounts and rebates are treated on the "
             "reconciliation report when an invoice is not paid on time. "
             "Follow each discount option by default: settlement discounts "
             "are revoked, while trade discounts, distribution allowances "
             "and rebates are still honoured.")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vuma_supplier_late_discount_policy = fields.Selection(
        related='company_id.vuma_supplier_late_discount_policy',
        readonly=False,
        string='Supplier Late-Payment Discount Policy')


class VumaSupplierDiscountOption(models.Model):
    _name = 'vuma.supplier.discount.option'
    _description = 'Supplier Rebate or Discount Option'
    _inherit = ['mail.thread']
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(
        string='Name', required=True, tracking=True,
        help="For example Trade Discount, Distribution Allowance or "
             "Settlement Discount.")
    partner_id = fields.Many2one(
        'res.partner', string='Supplier', required=True, index=True,
        domain="[('supplier_rank','>',0)]", ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', readonly=True)
    source = fields.Selection(
        DISCOUNT_SOURCES, string='Negotiated Through', required=True,
        default='direct_supplier', tracking=True,
        help="Direct supplier agreements normally stay fixed and only change "
             "when negotiated with someone senior to the salesperson. Buying "
             "group arrangements are negotiated monthly, can change at any "
             "time and fall away when the supplier is removed from the group.")
    negotiation_level = fields.Selection(
        NEGOTIATION_LEVELS, string='Negotiated At', required=True,
        default='salesperson', tracking=True,
        help="For a direct supplier an additional discount should have been "
             "agreed with someone higher than a salesperson. Buying group "
             "rebates are agreed by the buying group committee.")
    negotiated_with = fields.Char(
        string='Negotiated With', tracking=True,
        help="Who agreed this discount or rebate with us, for example the "
             "national buyer or the buying group committee.")
    discount_type = fields.Selection(
        SUPPLIER_DISCOUNT_TYPES, string='Type', required=True,
        default='trade', tracking=True)
    rate_percent = fields.Float(
        string='Percentage (%)', digits=(6, 3), required=True, default=0.0,
        tracking=True)
    applies_to = fields.Selection(
        DISCOUNT_APPLIES_TO, string='Applies To', required=True,
        default='outstanding', tracking=True)
    revoke_if_late = fields.Boolean(
        string='Revoked If Paid Late', default=False, tracking=True,
        help="When ticked, this discount is disallowed on invoices that are "
             "overdue or were paid after their due date. Settlement "
             "discounts normally behave this way; trade discounts, "
             "distribution allowances and rebates normally do not.")
    date_start = fields.Date(string='Valid From', tracking=True)
    date_end = fields.Date(string='Valid To', tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    notes = fields.Text(string='Notes')

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        for option in self:
            if not option.partner_id:
                continue
            partner = option.partner_id.commercial_partner_id
            if partner.vuma_supplier_type == 'buying_group':
                option.source = 'buying_group'
                option.negotiation_level = 'buying_group'
            else:
                option.source = 'direct_supplier'
                option.negotiation_level = 'salesperson'

    @api.onchange('discount_type')
    def _onchange_discount_type(self):
        for option in self:
            option.revoke_if_late = (
                option.discount_type in REVOKED_IF_LATE_BY_DEFAULT)

    @api.onchange('source')
    def _onchange_source(self):
        for option in self:
            if option.source == 'buying_group':
                option.negotiation_level = 'buying_group'
            elif option.negotiation_level == 'buying_group':
                option.negotiation_level = 'salesperson'

    @api.model_create_multi
    def create(self, vals_list):
        Partner = self.env['res.partner']
        for vals in vals_list:
            if 'revoke_if_late' not in vals:
                vals['revoke_if_late'] = (
                    vals.get('discount_type', 'trade')
                    in REVOKED_IF_LATE_BY_DEFAULT)
            if vals.get('partner_id') \
                    and ('source' not in vals
                         or 'negotiation_level' not in vals):
                partner = Partner.browse(
                    vals['partner_id']).commercial_partner_id
                is_group = partner.vuma_supplier_type == 'buying_group'
                if 'source' not in vals:
                    vals['source'] = ('buying_group' if is_group
                                      else 'direct_supplier')
                if 'negotiation_level' not in vals:
                    vals['negotiation_level'] = (
                        'buying_group' if is_group else 'salesperson')
        return super().create(vals_list)

    @api.constrains('rate_percent')
    def _check_rate_percent(self):
        for option in self:
            if not 0.0 <= option.rate_percent <= 100.0:
                raise ValidationError(_(
                    'A supplier discount or rebate percentage must be '
                    'between 0 and 100%.'))

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for option in self:
            if option.date_start and option.date_end \
                    and option.date_end < option.date_start:
                raise ValidationError(_(
                    'The end date cannot be before the start date.'))

    def _vuma_effective_revoke(self):
        """Return (revoke_if_late, policy_label) after company setting."""
        self.ensure_one()
        policy = (self.company_id.vuma_supplier_late_discount_policy
                  or 'option')
        if policy == 'honour_all':
            return False, _('Company policy: honour all discounts')
        if policy == 'revoke_all':
            return True, _('Company policy: revoke late-payment discounts')
        if self.revoke_if_late:
            return True, _('Option: revoked if paid late')
        return False, _('Option: honoured if paid late')


class VumaCreditorReconciliationWizard(models.TransientModel):
    _name = 'vuma.creditor.reconciliation.wizard'
    _description = 'Creditor Account Reconciliation'

    partner_id = fields.Many2one(
        'res.partner', string='Supplier', required=True,
        domain="[('supplier_rank','>',0)]")
    company_ids = fields.Many2many(
        'res.company', string='Companies', required=True,
        default=lambda self: (self.env.companies or self.env.company).ids)
    date_from = fields.Date(
        string='From', required=True,
        default=lambda self: fields.Date.context_today(self).replace(
            month=1, day=1))
    date_to = fields.Date(
        string='As At', required=True, default=fields.Date.context_today)
    currency_id = fields.Many2one(
        'res.currency', string='Currency', compute='_compute_currency')

    @api.depends('company_ids')
    def _compute_currency(self):
        for wizard in self:
            company = wizard.company_ids[:1] or wizard.env.company
            wizard.currency_id = company.currency_id

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_from and wizard.date_to \
                    and wizard.date_to < wizard.date_from:
                raise ValidationError(_(
                    'The as-at date cannot be before the from date.'))

    def _vuma_move_last_payment_date(self, move):
        partials = move.line_ids.matched_debit_ids \
            | move.line_ids.matched_credit_ids
        dates = [partial.max_date for partial in partials
                 if partial.max_date]
        return max(dates) if dates else False

    def _get_reconciliation_data(self):
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        partner_ids = [partner.id] + partner.child_ids.ids
        companies = self.company_ids or self.env.companies or self.env.company
        currency = self.currency_id or self.env.company.currency_id
        as_of = self.date_to
        date_from = self.date_from

        moves = self.env['account.move'].search([
            ('partner_id', 'in', partner_ids),
            ('company_id', 'in', companies.ids),
            ('move_type', 'in', ('in_invoice', 'in_refund')),
            ('state', '=', 'posted'),
            ('invoice_date', '<=', as_of),
        ], order='invoice_date, id')

        invoices = []
        details = []
        total_outstanding = 0.0
        for move in moves:
            signed_total = -move.amount_total_signed
            signed_residual = -move.amount_residual_signed
            signed_untaxed = -move.amount_untaxed_signed
            paid = signed_total - signed_residual
            due = move.invoice_date_due
            is_credit_note = move.move_type == 'in_refund'
            is_overdue = bool(
                not is_credit_note and signed_residual > 0
                and due and due < as_of)
            paid_date = self._vuma_move_last_payment_date(move)
            paid_late = bool(
                not is_credit_note and due and paid_date
                and paid_date > due)
            is_open = bool(
                move.currency_id.compare_amounts(signed_residual, 0.0) != 0)
            total_outstanding += signed_residual

            if not is_open and move.invoice_date < date_from:
                # Fully settled before the reporting period: it still does
                # not affect the balance, but it need not clutter the report.
                continue

            if is_credit_note:
                status = 'Credit Note'
            elif is_overdue:
                status = 'Overdue'
            elif signed_residual > 0:
                status = 'Outstanding'
            elif paid_late:
                status = 'Paid Late'
            else:
                status = 'Paid'

            days_overdue = 0
            if is_overdue and due:
                days_overdue = max(0, (as_of - due).days)
            age_days = 0
            if move.invoice_date:
                age_days = max(0, (as_of - move.invoice_date).days)
            if is_overdue:
                age_label = '%s days overdue' % days_overdue
            elif is_credit_note:
                age_label = ''
            elif signed_residual > 0:
                age_label = '%s days old' % age_days
            else:
                age_label = ''

            invoices.append({
                'name': move.name,
                'reference': move.ref or '',
                'type': move.move_type,
                'type_label': _('Credit Note') if is_credit_note
                else _('Invoice'),
                'invoice_date': move.invoice_date,
                'due_date': due,
                'age_label': age_label,
                'days_overdue': days_overdue,
                'age_days': age_days,
                'total': signed_total,
                'paid': paid,
                'outstanding': signed_residual,
                'status': status,
                'is_overdue': is_overdue,
                'paid_late': paid_late,
                'company': move.company_id.name,
            })
            details.append({
                'move': move,
                'untaxed': signed_untaxed,
                'residual': signed_residual,
                'is_credit_note': is_credit_note,
                'is_overdue': is_overdue or paid_late,
            })

        payment_records = self.env['account.payment'].search([
            ('partner_id', 'in', partner_ids),
            ('company_id', 'in', companies.ids),
            ('partner_type', '=', 'supplier'),
            ('payment_type', '=', 'outbound'),
            ('state', 'in', ('in_process', 'paid', 'reconciled')),
            ('date', '>=', date_from),
            ('date', '<=', as_of),
        ], order='date, id')
        payments = []
        for payment in payment_records:
            payments.append({
                'date': payment.date,
                'name': payment.name,
                'reference': (payment.memo or payment.payment_reference
                              or ''),
                'journal': payment.journal_id.name,
                'amount': payment.amount,
                'state': payment.state,
                'company': payment.company_id.name,
            })
        total_payments = sum(p['amount'] for p in payments)

        option_records = self.env['vuma.supplier.discount.option'].search([
            ('partner_id', 'in', partner_ids),
            ('company_id', 'in', companies.ids),
            ('active', '=', True),
        ], order='sequence, id')
        option_records = option_records.filtered(
            lambda option: (not option.date_start or option.date_start <= as_of)
            and (not option.date_end or option.date_end >= date_from))

        total_positive_open = sum(
            d['residual'] for d in details if d['residual'] > 0)
        overdue_positive_open = sum(
            d['residual'] for d in details
            if d['residual'] > 0 and d['is_overdue'])
        ontime_positive_open = total_positive_open - overdue_positive_open
        credits_open = total_outstanding - total_positive_open

        discounts = []
        total_discounts = 0.0
        total_revoked = 0.0
        total_fallen_away = 0.0
        for option in option_records:
            is_group_option = option.source == 'buying_group'
            option_partner = (
                option.partner_id.commercial_partner_id or option.partner_id)
            removal_date = (
                option_partner.vuma_buying_group_removed_date
                if is_group_option else False)
            revoke, policy_label = option._vuma_effective_revoke()
            type_label = dict(
                option._fields['discount_type'].selection).get(
                    option.discount_type, option.discount_type)
            applies_label = dict(
                option._fields['applies_to'].selection).get(
                    option.applies_to, option.applies_to)
            source_label = dict(
                option._fields['source'].selection).get(
                    option.source, option.source)
            rate = option.rate_percent or 0.0
            eligible = 0.0
            late_base = 0.0
            fallen_away_base = 0.0
            if option.applies_to == 'purchases':
                nominal_start = max(
                    date_from, option.date_start or date_from)
                nominal_end = min(as_of, option.date_end or as_of)
                if nominal_start > nominal_end:
                    continue
                nominal_details = [
                    d for d in details
                    if d['move'].invoice_date
                    and nominal_start <= d['move'].invoice_date <= nominal_end
                ]
                base_amount = sum(d['untaxed'] for d in nominal_details)
                if removal_date and removal_date < nominal_end:
                    active_end = max(nominal_start, removal_date)
                    active_details = [
                        d for d in nominal_details
                        if d['move'].invoice_date <= active_end
                    ]
                    post_details = [
                        d for d in nominal_details
                        if d['move'].invoice_date > removal_date
                    ]
                    fallen_away_base = sum(
                        d['untaxed'] for d in post_details)
                else:
                    active_details = nominal_details
                if revoke:
                    eligible = sum(
                        d['untaxed'] for d in active_details
                        if d['is_credit_note'] or not d['is_overdue'])
                    late_base = sum(
                        d['untaxed'] for d in active_details
                        if not d['is_credit_note'] and d['is_overdue'])
                else:
                    eligible = sum(d['untaxed'] for d in active_details)
                    late_base = 0.0
            else:
                # As-at report: a discount only applies if it is valid on the
                # report date and, for buying groups, the supplier is still a
                # member on that date.
                if option.date_start and option.date_start > as_of:
                    continue
                if option.date_end and option.date_end < as_of:
                    group_removal_cases = bool(
                        is_group_option and removal_date
                        and removal_date < as_of
                        and (not option.date_end
                             or removal_date <= option.date_end))
                    if not group_removal_cases:
                        continue
                base_amount = max(0.0, total_outstanding)
                if removal_date and removal_date < as_of:
                    fallen_away_base = base_amount
                    eligible = 0.0
                    late_base = 0.0
                elif revoke:
                    # Unapplied credit notes reduce the on-time balance first.
                    eligible = max(
                        0.0, ontime_positive_open + min(0.0, credits_open))
                    late_base = max(
                        0.0, min(overdue_positive_open,
                                 total_outstanding - eligible))
                else:
                    eligible = base_amount
                    late_base = 0.0
            discount_amount = eligible * rate / 100.0
            revoked_amount = late_base * rate / 100.0
            fallen_away_amount = fallen_away_base * rate / 100.0
            total_discounts += discount_amount
            total_revoked += revoked_amount
            total_fallen_away += fallen_away_amount
            if fallen_away_amount > 0:
                status = (_('Partially fell away after removal from buying group')
                          if discount_amount > 0 else
                          _('Fell away — supplier removed from buying group'))
            elif revoke and revoked_amount > 0:
                status = _('Revoked on late payment')
            elif discount_amount > 0:
                status = _('Applied')
            else:
                status = _('No amount eligible')
            discounts.append({
                'name': option.name,
                'type_label': type_label,
                'source_label': source_label,
                'rate_percent': rate,
                'applies_to': applies_label,
                'base_amount': base_amount,
                'eligible_base': eligible,
                'revoked_base': late_base,
                'fallen_away_base': fallen_away_base,
                'discount_amount': discount_amount,
                'revoked_amount': revoked_amount,
                'fallen_away_amount': fallen_away_amount,
                'revoke_if_late': revoke,
                'late_policy': policy_label,
                'status': status,
                'date_start': option.date_start,
                'date_end': option.date_end,
                'negotiated_with': option.negotiated_with or '',
                'negotiation_level': dict(
                    option._fields['negotiation_level'].selection).get(
                        option.negotiation_level, ''),
                'notes': option.notes or '',
            })

        total_without = total_outstanding
        total_with = total_without - total_discounts
        company0 = companies[:1]
        payment_term = partner.with_company(company0).property_supplier_payment_term_id
        return {
            'partner_name': partner.name,
            'partner_ref': partner.ref or '',
            'supplier_type_label': dict(
                partner._fields['vuma_supplier_type'].selection).get(
                    partner.vuma_supplier_type, ''),
            'buying_group_name': partner.vuma_buying_group_name or '',
            'buying_group_removed_date': partner.vuma_buying_group_removed_date,
            'buying_group_removal_reason': (
                partner.vuma_buying_group_removal_reason or ''),
            'supplier_credit_limit': partner.vuma_supplier_credit_limit or 0.0,
            'credit_terms_note': partner.vuma_supplier_credit_terms_note or '',
            'payment_terms': payment_term.name if payment_term else '',
            'company_names': ', '.join(companies.mapped('name')),
            'currency_name': currency.name,
            'date_from': date_from,
            'date_to': as_of,
            'invoices': invoices,
            'payments': payments,
            'total_payments': total_payments,
            'discounts': discounts,
            'total_outstanding': total_outstanding,
            'total_without_discount': total_without,
            'total_discounts': total_discounts,
            'total_revoked_discounts': total_revoked,
            'total_fallen_away_discounts': total_fallen_away,
            'total_potential_discounts': total_discounts + total_revoked,
            'total_with_discounts': total_with,
        }

    def action_print(self):
        self.ensure_one()
        return self.env.ref(
            'vuma_retail_ops.action_report_creditor_reconciliation'
        ).report_action(self)


class VumaSupplierPurchaseWizard(models.TransientModel):
    _name = 'vuma.supplier.purchase.wizard'
    _description = 'Supplier Purchases by Supplier Type'

    date_from = fields.Date(
        string='From', required=True,
        default=lambda self: fields.Date.context_today(self).replace(
            month=1, day=1))
    date_to = fields.Date(
        string='To', required=True, default=fields.Date.context_today)
    company_ids = fields.Many2many(
        'res.company', string='Companies', required=True,
        default=lambda self: (self.env.companies or self.env.company).ids)
    supplier_type = fields.Selection(
        [('all', 'All Suppliers'), ('direct', 'Direct Suppliers Only'),
         ('buying_group', 'Buying Groups Only')],
        string='Supplier Type', required=True, default='all')
    currency_id = fields.Many2one(
        'res.currency', string='Currency', compute='_compute_currency')

    @api.depends('company_ids')
    def _compute_currency(self):
        for wizard in self:
            company = wizard.company_ids[:1] or wizard.env.company
            wizard.currency_id = company.currency_id

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_to < wizard.date_from:
                raise ValidationError(_(
                    'The to date cannot be before the from date.'))

    def _get_report_data(self):
        self.ensure_one()
        companies = self.company_ids or self.env.companies or self.env.company
        moves = self.env['account.move'].search([
            ('company_id', 'in', companies.ids),
            ('move_type', 'in', ('in_invoice', 'in_refund')),
            ('state', '=', 'posted'),
            ('invoice_date', '>=', self.date_from),
            ('invoice_date', '<=', self.date_to),
        ], order='partner_id, company_id, invoice_date, id')

        groups = {}
        for move in moves:
            partner = move.partner_id.commercial_partner_id
            supplier_type = partner._vuma_supplier_type_on(
                move.invoice_date)
            if self.supplier_type != 'all' \
                    and supplier_type != self.supplier_type:
                continue
            key = (partner.id, move.company_id.id, supplier_type)
            rec = groups.setdefault(key, {
                'partner': partner,
                'company': move.company_id,
                'supplier_type': supplier_type,
                'buying_group_name': (
                    partner.vuma_buying_group_name or ''
                    if supplier_type == 'buying_group' else ''),
                'former_buying_group': bool(
                    supplier_type == 'direct'
                    and partner.vuma_supplier_type == 'buying_group'
                    and partner.vuma_buying_group_removed_date),
                'bill_count': 0,
                'credit_note_count': 0,
                'purchases_untaxed': 0.0,
                'purchases_total': 0.0,
            })
            if move.move_type == 'in_invoice':
                rec['bill_count'] += 1
            else:
                rec['credit_note_count'] += 1
            rec['purchases_untaxed'] += -move.amount_untaxed_signed
            rec['purchases_total'] += -move.amount_total_signed

        Discount = self.env['vuma.supplier.discount.option']
        Accrual = self.env['vuma.rebate.accrual']
        Claim = self.env['vuma.rebate.claim']
        lines = []
        for key, rec in groups.items():
            partner = rec['partner']
            company = rec['company']
            partner_ids = [partner.id] + partner.child_ids.ids
            options = Discount.search([
                ('partner_id', 'in', partner_ids),
                ('company_id', '=', company.id),
                ('active', '=', True),
            ], order='sequence, id')
            option_bits = []
            for option in options:
                if option.date_start and option.date_start > self.date_to:
                    continue
                if option.date_end and option.date_end < self.date_from:
                    continue
                revoke, _policy = option._vuma_effective_revoke()
                source_label = _('Buying Group') \
                    if option.source == 'buying_group' else _('Direct')
                option_bits.append('%s %.3g%% (%s, %s)' % (
                    option.name, option.rate_percent or 0.0,
                    source_label,
                    _('revoked if late') if revoke else _('honoured')))
            accruals = Accrual.search([
                ('partner_id', 'in', partner_ids),
                ('company_id', '=', company.id),
                ('period_end', '>=', self.date_from),
                ('period_start', '<=', self.date_to),
                ('state', '!=', 'cancelled'),
            ])
            claims = Claim.search([
                ('partner_id', 'in', partner_ids),
                ('company_id', '=', company.id),
                ('date_end', '>=', self.date_from),
                ('date_start', '<=', self.date_to),
            ])
            rebate_accrued = sum(accruals.mapped('amount'))
            rebate_claimed = sum(
                claims.filtered(
                    lambda c: c.state in ('submitted', 'approved',
                                          'settled')).mapped('claimed_amount'))
            rebate_settled = sum(
                (c.approved_amount or c.claimed_amount)
                for c in claims.filtered(lambda c: c.state == 'settled'))
            lines.append({
                'partner_name': partner.name,
                'partner_id': partner.id,
                'company_name': company.name,
                'supplier_type': rec['supplier_type'],
                'supplier_type_label': _('Buying Group')
                if rec['supplier_type'] == 'buying_group'
                else (_('Direct Supplier (left buying group)')
                      if rec['former_buying_group']
                      else _('Direct Supplier')),
                'buying_group_name': rec['buying_group_name'],
                'bill_count': rec['bill_count'],
                'credit_note_count': rec['credit_note_count'],
                'purchases_untaxed': rec['purchases_untaxed'],
                'purchases_total': rec['purchases_total'],
                'discount_summary': '; '.join(option_bits),
                'rebate_accrued': rebate_accrued,
                'rebate_claimed': rebate_claimed,
                'rebate_settled': rebate_settled,
                'rebate_outstanding': rebate_accrued - rebate_settled,
            })

        def _empty_totals():
            return {
                'supplier_count': 0,
                'bill_count': 0,
                'purchases_untaxed': 0.0,
                'purchases_total': 0.0,
                'rebate_accrued': 0.0,
                'rebate_claimed': 0.0,
                'rebate_settled': 0.0,
                'rebate_outstanding': 0.0,
            }

        def _add_total(totals, line):
            totals['bill_count'] += line['bill_count']
            totals['purchases_untaxed'] += line['purchases_untaxed']
            totals['purchases_total'] += line['purchases_total']
            totals['rebate_accrued'] += line['rebate_accrued']
            totals['rebate_claimed'] += line['rebate_claimed']
            totals['rebate_settled'] += line['rebate_settled']
            totals['rebate_outstanding'] += line['rebate_outstanding']

        lines.sort(key=lambda line: (
            line['supplier_type'] != 'direct', line['partner_name'],
            line['company_name']))
        direct_lines = [l for l in lines if l['supplier_type'] == 'direct']
        buying_lines = [
            l for l in lines if l['supplier_type'] == 'buying_group']
        totals = {
            'direct': _empty_totals(),
            'buying_group': _empty_totals(),
            'all': _empty_totals(),
        }
        for line in direct_lines:
            _add_total(totals['direct'], line)
            _add_total(totals['all'], line)
        for line in buying_lines:
            _add_total(totals['buying_group'], line)
            _add_total(totals['all'], line)
        totals['direct']['supplier_count'] = len(
            {(l['partner_id'], l['company_name']) for l in direct_lines})
        totals['buying_group']['supplier_count'] = len(
            {(l['partner_id'], l['company_name']) for l in buying_lines})
        totals['all']['supplier_count'] = len(
            {(l['partner_id'], l['company_name']) for l in lines})
        return {
            'date_from': self.date_from,
            'date_to': self.date_to,
            'company_names': ', '.join(companies.mapped('name')),
            'currency_name': self.currency_id.name,
            'supplier_type_label': dict(
                self._fields['supplier_type'].selection).get(
                    self.supplier_type, self.supplier_type),
            'lines': lines,
            'direct_lines': direct_lines,
            'buying_group_lines': buying_lines,
            'totals': totals,
        }

    def action_print(self):
        self.ensure_one()
        return self.env.ref(
            'vuma_retail_ops.action_report_supplier_purchases'
        ).report_action(self)
