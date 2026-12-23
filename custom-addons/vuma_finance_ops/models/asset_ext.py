# -*- coding: utf-8 -*-
"""Fixed asset enhancements: tax wear-and-tear, impairment and disposal."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaFixedAsset(models.Model):
    _inherit = 'vuma.fixed.asset'

    tax_wear_tear_rate = fields.Float(
        string='Tax Wear & Tear % (annual)',
        help='SARS wear-and-tear allowance percentage per year.')
    annual_tax_allowance = fields.Monetary(
        string='Annual Tax Allowance', compute='_compute_tax_allowance',
        store=True, currency_field='currency_id')
    impairment_amount = fields.Monetary(
        string='Impairment', currency_field='currency_id')
    impairment_account_id = fields.Many2one(
        'account.account', string='Impairment Expense Account')
    disposal_date = fields.Date(string='Disposal Date')
    disposal_proceeds = fields.Monetary(
        string='Disposal Proceeds', currency_field='currency_id')
    disposal_proceeds_account_id = fields.Many2one(
        'account.account', string='Proceeds Account',
        help='Asset/bank/receivable account debited with disposal proceeds.')
    gain_loss_account_id = fields.Many2one(
        'account.account', string='Gain / Loss on Disposal Account')
    disposal_gain_loss = fields.Monetary(
        string='Disposal Gain / Loss', currency_field='currency_id')

    @api.depends('cost', 'tax_wear_tear_rate')
    def _compute_tax_allowance(self):
        for asset in self:
            asset.annual_tax_allowance = (
                (asset.cost or 0.0) * (asset.tax_wear_tear_rate or 0.0) / 100.0)

    @api.depends('cost', 'depreciation_line_ids.amount',
                 'depreciation_line_ids.state', 'impairment_amount')
    def _compute_book_value(self):
        for asset in self:
            posted = sum(asset.depreciation_line_ids.filtered(
                lambda l: l.state == 'posted').mapped('amount'))
            asset.posted_amount = posted
            asset.book_value = (
                (asset.cost or 0.0) - posted - (asset.impairment_amount or 0.0))

    def action_record_impairment(self):
        for asset in self:
            if asset.state != 'running':
                raise UserError(_('Only a running asset can be impaired.'))
            if not asset.impairment_account_id:
                raise UserError(_('Select an impairment expense account.'))
            if asset.impairment_amount <= 0 or asset.impairment_amount > asset.book_value:
                raise UserError(_('Enter an impairment amount up to the book value.'))
            move = self.env['account.move'].with_company(asset.company_id).create({
                'move_type': 'entry',
                'date': fields.Date.context_today(asset),
                'ref': _('Impairment %s', asset.name),
                'company_id': asset.company_id.id,
                'journal_id': asset.journal_id.id,
                'line_ids': [
                    Command.create({
                        'name': _('Impairment %s', asset.name),
                        'account_id': asset.impairment_account_id.id,
                        'debit': asset.impairment_amount, 'credit': 0.0,
                    }),
                    Command.create({
                        'name': _('Accumulated impairment %s', asset.name),
                        'account_id': asset.accumulated_account_id.id,
                        'debit': 0.0, 'credit': asset.impairment_amount,
                    }),
                ],
            })
            move.action_post()
            self.env['vuma.audit.log'].log(asset, 'write', note='Asset impaired')
        return True

    def action_dispose(self):
        for asset in self:
            if asset.state != 'running':
                raise UserError(_('Only a running asset can be disposed.'))
            if not asset.disposal_date:
                raise UserError(_('Enter the disposal date.'))
            if not asset.gain_loss_account_id:
                raise UserError(_('Select a gain/loss on disposal account.'))
            posted = sum(asset.depreciation_line_ids.filtered(
                lambda l: l.state == 'posted').mapped('amount'))
            accumulated = posted + (asset.impairment_amount or 0.0)
            book_value = (asset.cost or 0.0) - accumulated
            proceeds = asset.disposal_proceeds or 0.0
            gain_loss = proceeds - book_value
            if proceeds and not asset.disposal_proceeds_account_id:
                raise UserError(_('Select the proceeds account for the disposal.'))
            lines = [
                Command.create({
                    'name': _('Dispose accumulated depreciation %s', asset.name),
                    'account_id': asset.accumulated_account_id.id,
                    'debit': accumulated, 'credit': 0.0,
                }),
                Command.create({
                    'name': _('Dispose asset cost %s', asset.name),
                    'account_id': asset.asset_account_id.id,
                    'debit': 0.0, 'credit': asset.cost,
                }),
            ]
            if proceeds:
                lines.append(Command.create({
                    'name': _('Disposal proceeds %s', asset.name),
                    'account_id': asset.disposal_proceeds_account_id.id,
                    'debit': proceeds, 'credit': 0.0,
                }))
            if gain_loss > 0:
                lines.append(Command.create({
                    'name': _('Gain on disposal %s', asset.name),
                    'account_id': asset.gain_loss_account_id.id,
                    'debit': 0.0, 'credit': gain_loss,
                }))
            elif gain_loss < 0:
                lines.append(Command.create({
                    'name': _('Loss on disposal %s', asset.name),
                    'account_id': asset.gain_loss_account_id.id,
                    'debit': -gain_loss, 'credit': 0.0,
                }))
            move = self.env['account.move'].with_company(asset.company_id).create({
                'move_type': 'entry',
                'date': asset.disposal_date,
                'ref': _('Disposal %s', asset.name),
                'company_id': asset.company_id.id,
                'journal_id': asset.journal_id.id,
                'line_ids': lines,
            })
            move.action_post()
            asset.write({
                'state': 'disposed',
                'disposal_gain_loss': round(gain_loss, 2),
            })
            self.env['vuma.audit.log'].log(asset, 'override', note='Asset disposed and posted')
        return True
