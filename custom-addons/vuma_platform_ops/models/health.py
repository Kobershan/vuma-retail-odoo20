# -*- coding: utf-8 -*-
"""System health alerts for mail, webhooks and overdue overdue/queue work."""
from datetime import timedelta

from odoo import _, api, fields, models


class VumaHealthAlert(models.Model):
    _name = 'vuma.health.alert'
    _description = 'System Health Alert'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Alert', required=True)
    check_type = fields.Selection(
        [('failed_mail', 'Failed Outgoing Mail'),
         ('webhook_dead', 'Webhook Dead Letters'),
         ('privacy_overdue', 'Overdue Privacy Request'),
         ('stale_intake', 'Stale AP Intake'),
         ('push_failed', 'Failed Push Notifications'),
         ('security_mfa', 'Users Without MFA')],
        string='Check', required=True, index=True)
    severity = fields.Selection(
        [('info', 'Info'), ('warning', 'Warning'), ('critical', 'Critical')],
        string='Severity', default='warning', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    date = fields.Datetime(string='Detected On', default=fields.Datetime.now)
    detail = fields.Text(string='Detail')
    state = fields.Selection(
        [('open', 'Open'), ('resolved', 'Resolved')],
        string='Status', default='open', required=True, index=True)
    resolved_date = fields.Datetime(string='Resolved On', readonly=True)

    def action_resolve(self):
        self.write({'state': 'resolved', 'resolved_date': fields.Datetime.now()})
        return True

    @api.model
    def _vuma_raise(self, check_type, severity, detail):
        existing = self.search([
            ('check_type', '=', check_type), ('state', '=', 'open')], limit=1)
        if existing:
            existing.write({'detail': detail, 'date': fields.Datetime.now()})
            return existing
        alert = self.create({
            'name': dict(self._fields['check_type'].selection).get(check_type, check_type),
            'check_type': check_type,
            'severity': severity,
            'detail': detail,
        })
        self.env['vuma.notification'].notify(
            alert,
            ['vuma_retail_ops.group_vuma_ops_manager',
             'vuma_retail_ops.group_vuma_owner'],
            _('System health alert: %s', alert.name), detail)
        return alert

    @api.model
    def _cron_health_check(self):
        found = set()
        failed_mail = self.env['mail.mail'].search_count([
            ('state', '=', 'exception')])
        if failed_mail:
            found.add('failed_mail')
            self._vuma_raise(
                'failed_mail', 'warning',
                _('%s outgoing email(s) are in exception state.', failed_mail))
        dead_hooks = self.env['vuma.webhook.delivery'].search_count([
            ('state', 'in', ('dead', 'failed')),
            ('attempts', '>=', 3)])
        if dead_hooks:
            found.add('webhook_dead')
            self._vuma_raise(
                'webhook_dead', 'warning',
                _('%s webhook deliveries failed repeatedly.', dead_hooks))
        today = fields.Date.context_today(self)
        overdue_privacy = self.env['vuma.privacy.request'].search_count([
            ('state', 'not in', ('completed', 'rejected')),
            ('due_date', '<', today)])
        if overdue_privacy:
            found.add('privacy_overdue')
            self._vuma_raise(
                'privacy_overdue', 'critical',
                _('%s privacy request(s) are past the 30-day due date.', overdue_privacy))
        stale_intake = self.env['vuma.document.intake'].search_count([
            ('state', '=', 'new'),
            ('create_date', '<', fields.Datetime.now() - timedelta(days=1))])
        if stale_intake:
            found.add('stale_intake')
            self._vuma_raise(
                'stale_intake', 'info',
                _('%s AP intake document(s) are still unprocessed.', stale_intake))
        failed_push = self.env['vuma.push.notification'].search_count([
            ('state', '=', 'failed'), ('attempts', '>=', 3)])
        if failed_push:
            found.add('push_failed')
            self._vuma_raise(
                'push_failed', 'warning',
                _('%s push notifications failed after retries.', failed_push))
        # Resolve alerts whose condition has cleared.
        self.search([
            ('state', '=', 'open'),
            ('check_type', 'not in', list(found) or ['__none__']),
        ]).action_resolve()
        return len(found)
