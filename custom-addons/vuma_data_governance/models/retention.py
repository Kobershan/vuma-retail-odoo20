# -*- coding: utf-8 -*-
"""Retention runs: scan due records, approve, dispose/anonymise/archive, export."""
import base64
import csv
import io
from datetime import datetime, time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaRetentionRun(models.Model):
    _name = 'vuma.retention.run'
    _description = 'Retention Disposal Run'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Run', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    date = fields.Date(
        string='Run Date', default=fields.Date.context_today, required=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('scanned', 'Scanned / Pending Approval'),
         ('approved', 'Approved'), ('completed', 'Completed'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.retention.line', 'run_id', string='Candidates', copy=False)
    candidate_count = fields.Integer(compute='_compute_counts', store=True)
    disposed_count = fields.Integer(compute='_compute_counts', store=True)
    export_file = fields.Binary(string='Disposal Evidence', attachment=True, readonly=True)
    export_filename = fields.Char(string='File Name', readonly=True)
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.retention.run') or _('New')
        return super().create(vals_list)

    @api.depends('line_ids.state')
    def _compute_counts(self):
        for run in self:
            run.candidate_count = len(run.line_ids)
            run.disposed_count = len(run.line_ids.filtered(
                lambda l: l.state in ('disposed', 'archived', 'retained')))

    def action_scan(self):
        for run in self:
            if run.state not in ('draft', 'scanned'):
                raise UserError(_('Only a draft or scanned run can be rescanned.'))
            run.line_ids.unlink()
            company = run.company_id
            regimes = self.env['vuma.storage.rule']._vuma_applicable_regimes(company)
            rules = self.env['vuma.storage.rule'].search([
                ('state', '=', 'approved'),
                ('regime_id', 'in', regimes.ids),
                '|', ('company_id', '=', False), ('company_id', '=', company.id),
                ('target_model', '!=', False),
            ])
            picked = {}
            today = run.date or fields.Date.context_today(run)
            for rule in rules:
                if rule.target_model not in self.env:
                    continue
                model = self.env[rule.target_model].with_context(active_test=False)
                if rule.date_field not in model._fields:
                    continue
                cutoff = today - timedelta(days=rule.retention_days or 0)
                field = model._fields[rule.date_field]
                if field.type == 'datetime':
                    value = datetime.combine(cutoff, time.max)
                else:
                    value = cutoff
                records = model.search([(rule.date_field, '<=', value)])
                for record in records:
                    key = (rule.target_model, record.id)
                    if key in picked:
                        if rule.retention_days <= picked[key][1].retention_days:
                            continue
                    picked[key] = (record, rule)
            for (model_name, record_id), (record, rule) in picked.items():
                start = self.env['vuma.storage.rule']._vuma_record_start_date(
                    record, rule.date_field or 'create_date')
                end = start + timedelta(days=rule.retention_days or 0)
                category = rule.data_category_id
                held = self.env['vuma.legal.hold']._vuma_is_held(
                    record, category=category)
                self.env['vuma.retention.line'].create({
                    'run_id': run.id,
                    'rule_id': rule.id,
                    'category_id': category.id,
                    'record_model': model_name,
                    'record_id': record.id,
                    'record_name': record.display_name,
                    'record_date': start,
                    'retention_end_date': end,
                    'action': rule.action,
                    'state': 'blocked_by_hold' if held else 'candidate',
                    'note': _('Under legal hold') if held else False,
                })
            run.state = 'scanned'
            self.env['vuma.audit.log'].log(
                run, 'post', note='Retention scan completed: %s candidate(s)' % len(run.line_ids))
        return True

    def action_approve(self):
        for run in self:
            if run.state != 'scanned':
                raise UserError(_('Scan the run before approving it.'))
            run.line_ids.filtered(lambda l: l.state == 'candidate').write(
                {'state': 'approved'})
            run.state = 'approved'
            self.env['vuma.audit.log'].log(run, 'approve', note='Retention run approved')
        return True

    def _vuma_anonymise_partner(self, partner):
        partner.with_context(vuma_retention_override=True).write({
            'name': 'REDACTED-%s' % partner.id,
            'email': False,
            'phone': False,
            'street': False,
            'street2': False,
            'city': False,
            'zip': False,
            'vat': False,
            'comment': False,
            'vuma_anonymised': True,
        })

    def action_execute(self):
        for run in self:
            if run.state != 'approved':
                raise UserError(_('Approve the retention run before executing it.'))
            for line in run.line_ids:
                if line.state != 'approved':
                    continue
                record = None
                if line.record_model in self.env:
                    record = self.env[line.record_model].with_context(
                        active_test=False).browse(line.record_id)
                    if not record.exists():
                        line.write({'state': 'skipped', 'note': _('Record no longer exists')})
                        continue
                if record and self.env['vuma.legal.hold']._vuma_is_held(
                        record, category=line.category_id):
                    line.write({'state': 'blocked_by_hold', 'note': _('Under legal hold')})
                    continue
                if line.action == 'retain':
                    line.write({
                        'state': 'retained',
                        'note': _('Rule requires indefinite retention'),
                        'disposed_date': fields.Date.context_today(run),
                        'disposed_by_id': self.env.user.id,
                    })
                elif line.action == 'delete':
                    try:
                        with self.env.cr.savepoint():
                            record.unlink()
                        line.write({
                            'state': 'disposed',
                            'disposed_date': fields.Date.context_today(run),
                            'disposed_by_id': self.env.user.id,
                            'note': _('Deleted under storage rule'),
                        })
                    except Exception as exc:
                        line.write({'state': 'error', 'note': str(exc)[:1000]})
                elif line.action == 'anonymise':
                    try:
                        with self.env.cr.savepoint():
                            if record._name == 'res.partner':
                                run._vuma_anonymise_partner(record)
                            elif hasattr(record, 'action_vuma_anonymise'):
                                record.action_vuma_anonymise()
                            elif hasattr(record, '_vuma_anonymise_record'):
                                record._vuma_anonymise_record()
                            else:
                                line.write({
                                    'state': 'skipped',
                                    'note': _('No anonymiser is defined for this model'),
                                })
                                continue
                        line.write({
                            'state': 'disposed',
                            'disposed_date': fields.Date.context_today(run),
                            'disposed_by_id': self.env.user.id,
                            'note': _('Anonymised under storage rule'),
                        })
                    except Exception as exc:
                        line.write({'state': 'error', 'note': str(exc)[:1000]})
                elif line.action == 'archive':
                    if record and 'active' in record._fields:
                        record.write({'active': False})
                        line.write({
                            'state': 'archived',
                            'disposed_date': fields.Date.context_today(run),
                            'disposed_by_id': self.env.user.id,
                            'note': _('Archived under storage rule'),
                        })
                    else:
                        line.write({
                            'state': 'skipped',
                            'note': _('Model has no active/archive field'),
                        })
            run.state = 'completed'
            run._vuma_build_export()
            self.env['vuma.audit.log'].log(run, 'post', note='Retention run executed')
        return True

    def _vuma_build_export(self):
        for run in self:
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow([
                'Run', 'Company', 'Rule', 'Category', 'Model', 'Record ID',
                'Record Name', 'Record Date', 'Retention End', 'Action',
                'State', 'Disposed Date', 'Disposed By', 'Note'])
            for line in run.line_ids:
                writer.writerow([
                    run.name, run.company_id.name,
                    line.rule_id.name, line.category_id.name,
                    line.record_model, line.record_id, line.record_name or '',
                    line.record_date or '', line.retention_end_date or '',
                    line.action, line.state, line.disposed_date or '',
                    line.disposed_by_id.name or '', line.note or '',
                ])
            content = stream.getvalue().encode('utf-8')
            run.write({
                'export_file': base64.b64encode(content).decode('utf-8'),
                'export_filename': 'retention-evidence-%s.csv' % run.name.replace('/', '-'),
            })
        return True

    def action_export(self):
        self._vuma_build_export()
        return True

    @api.model
    def _cron_scheduled_scan(self):
        """Create a pending-approval scan for each company with enforced rules."""
        created = self.browse()
        for company in self.env['res.company'].search([]):
            regimes = self.env['vuma.storage.rule']._vuma_applicable_regimes(company)
            if not regimes:
                continue
            rules = self.env['vuma.storage.rule'].search_count([
                ('state', '=', 'approved'),
                ('regime_id', 'in', regimes.ids),
                '|', ('company_id', '=', False), ('company_id', '=', company.id),
                ('target_model', '!=', False),
            ])
            if not rules:
                continue
            run = self.create({'company_id': company.id})
            run.action_scan()
            created |= run
        return created

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True


class VumaRetentionLine(models.Model):
    _name = 'vuma.retention.line'
    _description = 'Retention Disposal Line'
    _order = 'id'

    run_id = fields.Many2one(
        'vuma.retention.run', required=True, ondelete='cascade', index=True)
    rule_id = fields.Many2one('vuma.storage.rule', string='Rule')
    category_id = fields.Many2one('vuma.data.category', string='Category')
    record_model = fields.Char(string='Model')
    record_id = fields.Integer(string='Record ID')
    record_name = fields.Char(string='Record')
    record_date = fields.Date(string='Record Date')
    retention_end_date = fields.Date(string='Retention Ends')
    action = fields.Selection(
        [('delete', 'Delete'), ('anonymise', 'Anonymise'),
         ('archive', 'Archive'), ('retain', 'Retain Indefinitely')],
        string='Action')
    state = fields.Selection(
        [('candidate', 'Candidate'), ('approved', 'Approved'),
         ('blocked_by_hold', 'Blocked by Legal Hold'),
         ('disposed', 'Disposed'), ('archived', 'Archived'),
         ('retained', 'Retained'), ('skipped', 'Skipped'), ('error', 'Error')],
        string='Status', default='candidate', required=True)
    disposed_date = fields.Date(string='Disposed On')
    disposed_by_id = fields.Many2one('res.users', string='Disposed By')
    note = fields.Text(string='Note')
