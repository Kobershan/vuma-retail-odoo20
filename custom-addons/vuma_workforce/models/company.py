# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_payroll_expense_account_id = fields.Many2one(
        'account.account', string='Payroll Expense Account')
    vuma_payroll_payable_account_id = fields.Many2one(
        'account.account', string='Payroll Payable Account')
    vuma_paye_account_id = fields.Many2one(
        'account.account', string='PAYE Payable Account')
    vuma_uif_account_id = fields.Many2one(
        'account.account', string='UIF Payable Account')
    vuma_sdl_account_id = fields.Many2one(
        'account.account', string='SDL Payable Account')
    vuma_payroll_bank_account_id = fields.Many2one(
        'account.account', string='Payroll Bank Account')
    vuma_salary_journal_id = fields.Many2one(
        'account.journal', string='Payroll Journal')
    vuma_sdl_applicable = fields.Boolean(
        string='Company is liable for SDL', default=True)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vuma_payroll_expense_account_id = fields.Many2one(
        related='company_id.vuma_payroll_expense_account_id', readonly=False)
    vuma_payroll_payable_account_id = fields.Many2one(
        related='company_id.vuma_payroll_payable_account_id', readonly=False)
    vuma_paye_account_id = fields.Many2one(
        related='company_id.vuma_paye_account_id', readonly=False)
    vuma_uif_account_id = fields.Many2one(
        related='company_id.vuma_uif_account_id', readonly=False)
    vuma_sdl_account_id = fields.Many2one(
        related='company_id.vuma_sdl_account_id', readonly=False)
    vuma_payroll_bank_account_id = fields.Many2one(
        related='company_id.vuma_payroll_bank_account_id', readonly=False)
    vuma_salary_journal_id = fields.Many2one(
        related='company_id.vuma_salary_journal_id', readonly=False)
    vuma_sdl_applicable = fields.Boolean(
        related='company_id.vuma_sdl_applicable', readonly=False)
