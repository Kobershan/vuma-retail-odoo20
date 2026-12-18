# -*- coding: utf-8 -*-
"""Generate a full year of SARS filing obligations with due dates."""
import calendar
from datetime import date, timedelta

from odoo import fields, models
from odoo.exceptions import UserError


def _month_end(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def _next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def _business_day(day):
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _last_business_day(year, month):
    return _business_day(_month_end(year, month))


class VumaSarsGenerateWizard(models.TransientModel):
    _name = 'vuma.sars.generate.wizard'
    _description = 'Generate SARS Filing Calendar'

    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    year = fields.Integer(
        string='Calendar Year', required=True,
        default=lambda self: fields.Date.context_today(self).year)
    include_vat = fields.Boolean(string='VAT201 Returns', default=True)
    vat_frequency = fields.Selection(
        [('monthly', 'Monthly'), ('bimonthly', 'Every Two Months')],
        string='VAT Frequency', default='monthly')
    include_emp201 = fields.Boolean(string='EMP201 Monthly Employer Declarations', default=True)
    include_emp501 = fields.Boolean(string='EMP501 Annual Employer Reconciliation', default=True)
    include_irp6 = fields.Boolean(string='IRP6 Provisional Tax', default=True)
    include_itr14 = fields.Boolean(string='ITR14 Company Income Tax', default=True)
    include_cipc = fields.Boolean(string='CIPC Annual Return', default=True)

    def _create_return(self, return_type, period_label, date_from, date_to, due_date):
        existing = self.env['vuma.sars.return'].search([
            ('company_id', '=', self.company_id.id),
            ('return_type', '=', return_type),
            ('period_label', '=', period_label),
            ('state', '!=', 'cancelled'),
        ], limit=1)
        if existing:
            return existing
        return self.env['vuma.sars.return'].create({
            'company_id': self.company_id.id,
            'return_type': return_type,
            'period_label': period_label,
            'date_from': date_from,
            'date_to': date_to,
            'due_date': due_date,
        })

    def action_generate(self):
        self.ensure_one()
        if self.year < 2000 or self.year > 2100:
            raise UserError('Enter a valid calendar year.')
        created = self.env['vuma.sars.return']
        year = self.year
        if self.include_vat:
            if self.vat_frequency == 'monthly':
                periods = [(m, m) for m in range(1, 13)]
            else:
                periods = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12)]
            for start_month, end_month in periods:
                date_from = date(year, start_month, 1)
                date_to = _month_end(year, end_month)
                next_year, next_month = _next_month(year, end_month)
                due = _last_business_day(next_year, next_month)
                label = '%04d-%02d' % (year, start_month) if start_month == end_month \
                    else '%04d-%02d to %04d-%02d' % (
                        year, start_month, year, end_month)
                created |= self._create_return(
                    'vat201', label, date_from, date_to, due)
        if self.include_emp201:
            for month in range(1, 13):
                date_from = date(year, month, 1)
                date_to = _month_end(year, month)
                next_year, next_month = _next_month(year, month)
                due = _business_day(date(next_year, next_month, 7))
                created |= self._create_return(
                    'emp201', '%04d-%02d' % (year, month),
                    date_from, date_to, due)
        if self.include_emp501:
            tax_year = year
            date_from = date(year - 1, 3, 1)
            date_to = _month_end(year, 2)
            due = _last_business_day(year, 10)
            created |= self._create_return(
                'emp501', '%04d year of assessment' % tax_year,
                date_from, date_to, due)
        if self.include_irp6:
            first_from = date(year, 3, 1)
            first_to = date(year, 8, 31)
            first_due = _last_business_day(year, 8)
            created |= self._create_return(
                'irp6', '%04d first period (Mar-Aug)' % year,
                first_from, first_to, first_due)
            second_from = date(year, 9, 1)
            second_to = _month_end(year + 1, 2)
            second_due = _last_business_day(year + 1, 2)
            created |= self._create_return(
                'irp6', '%04d second period (Sep-Feb)' % year,
                second_from, second_to, second_due)
        if self.include_itr14:
            date_from = date(year - 1, 3, 1)
            date_to = _month_end(year, 2)
            due = _last_business_day(year + 1, 2)
            created |= self._create_return(
                'itr14', '%04d year of assessment' % year,
                date_from, date_to, due)
        if self.include_cipc:
            date_from = date(year, 1, 1)
            date_to = date(year, 12, 31)
            due = _last_business_day(year + 1, 1)
            created |= self._create_return(
                'cipc', '%04d annual return' % year,
                date_from, date_to, due)
        return {
            'type': 'ir.actions.act_window',
            'name': 'SARS Returns',
            'res_model': 'vuma.sars.return',
            'view_mode': 'list,form',
            'domain': [('company_id', '=', self.company_id.id)],
        }
