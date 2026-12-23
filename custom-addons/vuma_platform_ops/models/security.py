# -*- coding: utf-8 -*-
"""Security audit (MFA coverage) and approval delegation."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_require_mfa = fields.Boolean(
        string='Require MFA for Internal Users', default=False)
    vuma_password_min_length = fields.Integer(
        string='Minimum Password Length', default=12)


class VumaSecurityAudit(models.TransientModel):
    _name = 'vuma.security.audit'
    _description = 'Security / MFA Audit'

    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    line_ids = fields.One2many(
        'vuma.security.audit.line', 'audit_id', string='Users')
    missing_mfa_count = fields.Integer(string='Users Without MFA', readonly=True)
    admin_without_mfa_count = fields.Integer(
        string='Administrators Without MFA', readonly=True)

    def action_scan(self):
        self.ensure_one()
        self.line_ids.unlink()
        users = self.env['res.users'].search([
            ('active', '=', True), ('share', '=', False)])
        missing = 0
        admin_missing = 0
        for user in users:
            has_mfa = bool(getattr(user, 'totp_enabled', False))
            is_admin = user.has_group('base.group_system')
            if not has_mfa:
                missing += 1
            if is_admin and not has_mfa:
                admin_missing += 1
            self.env['vuma.security.audit.line'].create({
                'audit_id': self.id,
                'user_id': user.id,
                'login': user.login,
                'is_admin': is_admin,
                'has_mfa': has_mfa,
                'compliant': has_mfa or not (self.company_id.vuma_require_mfa or is_admin),
            })
        self.write({
            'missing_mfa_count': missing,
            'admin_without_mfa_count': admin_missing,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaSecurityAuditLine(models.TransientModel):
    _name = 'vuma.security.audit.line'
    _description = 'Security Audit Line'

    audit_id = fields.Many2one(
        'vuma.security.audit', required=True, ondelete='cascade')
    user_id = fields.Many2one('res.users', string='User')
    login = fields.Char(string='Login')
    is_admin = fields.Boolean(string='Administrator')
    has_mfa = fields.Boolean(string='MFA Enabled')
    compliant = fields.Boolean(string='Compliant')


class VumaApprovalDelegation(models.Model):
    _name = 'vuma.approval.delegation'
    _description = 'Approval Delegation'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(string='Reason', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    delegator_id = fields.Many2one(
        'res.users', string='Delegator', required=True,
        default=lambda self: self.env.user)
    delegate_id = fields.Many2one('res.users', string='Delegate', required=True)
    date_from = fields.Date(
        string='From', required=True, default=fields.Date.context_today)
    date_to = fields.Date(string='To', required=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'), ('expired', 'Expired'),
         ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    active_now = fields.Boolean(
        string='Active Now', compute='_compute_active_now')

    @api.depends('state', 'date_from', 'date_to')
    def _compute_active_now(self):
        today = fields.Date.context_today(self)
        for delegation in self:
            delegation.active_now = (
                delegation.state == 'active'
                and delegation.date_from <= today <= delegation.date_to)

    def action_activate(self):
        for delegation in self:
            if delegation.delegator_id == delegation.delegate_id:
                raise UserError(_('Delegator and delegate must be different users.'))
            if delegation.date_to < delegation.date_from:
                raise UserError(_('Delegation end date cannot be before start date.'))
            delegation.state = 'active'
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True

    @api.model
    def _vuma_active_delegations(self, user, date_value=None):
        today = date_value or fields.Date.context_today(self)
        return self.search([
            ('state', '=', 'active'),
            ('delegator_id', '=', user.id),
            ('date_from', '<=', today),
            ('date_to', '>=', today),
        ])
