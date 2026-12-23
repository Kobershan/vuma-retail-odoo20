# -*- coding: utf-8 -*-
"""Governance registers: regimes, categories, company profiles, rules, holds."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

SECTORS = [
    ('baseline', 'Cross-Sector Baseline'),
    ('financial', 'Financial Services'),
    ('healthcare', 'Healthcare / Medical'),
    ('pharmaceutical', 'Pharmaceutical / GxP'),
    ('retail', 'Retail / Wholesale / Consumer'),
]

CATEGORY_TYPES = [
    ('general', 'General Business'),
    ('personal', 'Personal Information'),
    ('financial', 'Financial Records'),
    ('health', 'Health / Medical Records'),
    ('pharmaceutical', 'Pharmaceutical / GxP Records'),
    ('retail', 'Retail / Consumer Records'),
    ('card', 'Cardholder Data'),
    ('cctv', 'CCTV / Media'),
    ('employee', 'Employee Records'),
    ('marketing', 'Marketing Consent'),
]

ACTIONS = [
    ('delete', 'Delete'),
    ('anonymise', 'Anonymise'),
    ('archive', 'Archive'),
    ('retain', 'Retain Indefinitely'),
]
ACTION_PRIORITY = {'delete': 1, 'anonymise': 2, 'archive': 3, 'retain': 4}

ENCRYPTION_LEVELS = [
    ('none', 'No Specific Requirement'),
    ('in_transit', 'TLS / Encryption in Transit'),
    ('at_rest', 'Encryption at Rest'),
    ('field', 'Field-Level / Tokenised'),
]
ENCRYPTION_PRIORITY = {'none': 0, 'in_transit': 1, 'at_rest': 2, 'field': 3}

ACCESS_LEVELS = [
    ('standard', 'Standard Internal Access'),
    ('restricted', 'Restricted Group'),
    ('privileged', 'Privileged / MFA + Audit'),
]
ACCESS_PRIORITY = {'standard': 0, 'restricted': 1, 'privileged': 2}

MODEL_CATEGORY_MAP = {
    'res.partner': 'personal_data',
    'account.move': 'financial_records',
    'account.move.line': 'financial_records',
    'account.payment': 'financial_records',
    'stock.picking': 'retail_transactions',
    'stock.move': 'retail_transactions',
    'hr.employee': 'employee_records',
    'ir.attachment': 'business_documents',
    'stock.lot': 'pharma_gxp',
    'vuma.recall': 'pharma_gxp',
    'vuma.qc.inspection': 'pharma_gxp',
    'vuma.temperature.log': 'pharma_gxp',
    'vuma.privacy.request': 'personal_data',
    'vuma.rma': 'retail_transactions',
}


class VumaDataRegime(models.Model):
    _name = 'vuma.data.regime'
    _description = 'Data Protection / Sector Regime'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'sector, country_id, name'
    _vuma_audit_fields = ('active', 'law_reference', 'version')

    name = fields.Char(string='Regime', required=True)
    code = fields.Char(string='Code', required=True, index=True)
    country_id = fields.Many2one('res.country', string='Jurisdiction', required=True)
    sector = fields.Selection(SECTORS, string='Sector', required=True, default='baseline')
    regulator = fields.Char(string='Regulator / Authority')
    law_reference = fields.Char(string='Law / Regulation Reference')
    summary = fields.Text(string='Summary')
    version = fields.Char(string='Version')
    effective_date = fields.Date(string='Effective From')
    review_date = fields.Date(string='Next Legal Review')
    is_baseline = fields.Boolean(
        string='Applies as Jurisdiction Baseline',
        default=False, help='Applies to every active company profile in the same country.')
    active = fields.Boolean(default=True)
    rule_ids = fields.One2many('vuma.storage.rule', 'regime_id', string='Storage Rules')
    notes = fields.Text(string='Notes')

    _sql_constraints = [
        ('regime_code_unique', 'unique(code)', 'Regime code must be unique.'),
    ]


class VumaDataCategory(models.Model):
    _name = 'vuma.data.category'
    _description = 'Data Category'
    _order = 'sequence, name'

    name = fields.Char(string='Data Category', required=True)
    code = fields.Char(string='Code', required=True, index=True)
    sequence = fields.Integer(default=10)
    category_type = fields.Selection(
        CATEGORY_TYPES, string='Category Type', required=True, default='general')
    special_personal_data = fields.Boolean(string='Special Personal Information')
    description = fields.Text(string='Description')
    active = fields.Boolean(default=True)
    rule_ids = fields.One2many('vuma.storage.rule', 'data_category_id', string='Rules')

    _sql_constraints = [
        ('category_code_unique', 'unique(code)', 'Data category code must be unique.'),
    ]


class VumaCompanyComplianceProfile(models.Model):
    _name = 'vuma.company.compliance.profile'
    _description = 'Company Compliance Profile'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'company_id, sector, id'
    _vuma_audit_fields = ('active', 'sector', 'jurisdiction_id')

    name = fields.Char(string='Profile', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True)
    jurisdiction_id = fields.Many2one(
        'res.country', string='Jurisdiction',
        default=lambda self: self.env.company.country_id)
    sector = fields.Selection(SECTORS, string='Sector', required=True, default='baseline')
    regime_ids = fields.Many2many(
        'vuma.data.regime', string='Regimes',
        help='Sector/jurisdiction regimes that apply to this company.')
    active = fields.Boolean(default=True)
    owner_id = fields.Many2one('res.users', string='Compliance Owner')
    review_date = fields.Date(string='Next Review')
    notes = fields.Text(string='Notes')

    @api.constrains('company_id', 'sector', 'jurisdiction_id')
    def _check_unique_sector(self):
        for profile in self:
            clash = self.search([
                ('id', '!=', profile.id),
                ('company_id', '=', profile.company_id.id),
                ('sector', '=', profile.sector),
                ('jurisdiction_id', '=', profile.jurisdiction_id.id),
                ('active', '=', True),
            ])
            if clash:
                raise ValidationError(_(
                    'An active profile for this company, sector and jurisdiction already exists.'))

    def _vuma_applicable_regimes(self):
        self.ensure_one()
        company = self.company_id
        profiles = self.search([
            ('company_id', '=', company.id), ('active', '=', True)])
        regimes = profiles.mapped('regime_ids')
        country = (
            company.country_id
            or profiles.mapped('jurisdiction_id')[:1]
            or self.env.company.country_id)
        baselines = self.env['vuma.data.regime'].search([
            ('active', '=', True), ('is_baseline', '=', True),
            '|', ('country_id', '=', country.id), ('country_id', '=', False),
        ])
        return (regimes | baselines).filtered('active')

    def action_view_storage_audit(self):
        self.ensure_one()
        audit = self.env['vuma.storage.audit'].create({
            'company_id': self.company_id.id})
        audit.action_scan()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vuma.storage.audit',
            'res_id': audit.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaStorageRule(models.Model):
    _name = 'vuma.storage.rule'
    _description = 'Data Storage Rule'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'regime_id, data_category_id, priority, id'
    _vuma_audit_fields = ('state', 'retention_days', 'action', 'encryption_level')

    name = fields.Char(string='Storage Rule', required=True)
    regime_id = fields.Many2one(
        'vuma.data.regime', string='Regime', required=True, ondelete='cascade', index=True)
    data_category_id = fields.Many2one(
        'vuma.data.category', string='Data Category', required=True, index=True,
        ondelete='restrict')
    company_id = fields.Many2one(
        'res.company', string='Company Override',
        help='Leave empty for the regime baseline; set to make a stricter '
             'company-specific rule.')
    target_model = fields.Char(
        string='Target Model', help='For example account.move or res.partner. '
               'Required for automatic retention scans and disposal guards.')
    date_field = fields.Char(
        string='Retention Start Field', default='create_date',
        help='Date/datetime field on Target Model from which retention runs.')
    retention_days = fields.Integer(
        string='Retention Period (days)', required=True, default=1825,
        help='Minimum period the record must be kept before disposal.')
    trigger = fields.Selection(
        [('record_date', 'Record / Creation Date'),
         ('transaction_date', 'Transaction Date'),
         ('account_closure', 'Account Closure'),
         ('employee_exit', 'Employee Exit'),
         ('contract_end', 'Contract End'),
         ('batch_expiry', 'Batch Expiry'),
         ('last_activity', 'Last Activity')],
        string='Retention Trigger', required=True, default='record_date')
    action = fields.Selection(
        ACTIONS, string='Action After Retention', required=True, default='delete')
    mandatory = fields.Boolean(
        string='Mandatory Legal Minimum', default=True,
        help='Mandatory rules cannot be weakened by a company override.')
    encryption_level = fields.Selection(
        ENCRYPTION_LEVELS, string='Encryption Requirement', default='none')
    access_level = fields.Selection(
        ACCESS_LEVELS, string='Access Requirement', default='standard')
    residency_region = fields.Char(
        string='Required Storage Region', help='For example ZA or af-south-1.')
    immutable = fields.Boolean(string='Immutable / WORM Archive Required')
    backup_retention_days = fields.Integer(string='Backup Retention (days)', default=30)
    block_early_disposal = fields.Boolean(
        string='Block Early Deletion / Anonymisation', default=True)
    priority = fields.Integer(string='Priority', default=10)
    owner_id = fields.Many2one('res.users', string='Rule Owner')
    effective_date = fields.Date(
        string='Effective From', default=fields.Date.context_today)
    review_date = fields.Date(string='Next Review')
    state = fields.Selection(
        [('draft', 'Draft - Legal Sign-off Pending'),
         ('approved', 'Approved / Enforced'), ('retired', 'Retired')],
        string='Status', default='draft', required=True, tracking=True, index=True)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True)
    approved_date = fields.Date(string='Approved On', readonly=True)
    notes = fields.Text(string='Notes / Legal Citation')

    def action_approve(self):
        for rule in self:
            if rule.state != 'draft':
                raise UserError(_('Only a draft rule can be approved.'))
            rule.write({
                'state': 'approved',
                'approved_by_id': self.env.user.id,
                'approved_date': fields.Date.context_today(rule),
            })
            self.env['vuma.audit.log'].log(rule, 'approve', note='Storage rule approved')
        return True

    def action_retire(self):
        self.write({'state': 'retired'})
        return True

    @api.constrains('target_model', 'date_field')
    def _check_target_model(self):
        for rule in self:
            if not rule.target_model:
                continue
            if rule.target_model not in self.env:
                raise ValidationError(_(
                    '%s is not a valid model on the target rule.', rule.target_model))
            if rule.date_field and rule.date_field not in self.env[rule.target_model]._fields:
                raise ValidationError(_(
                    'Model %(model)s has no field %(field)s.',
                    model=rule.target_model, field=rule.date_field))

    # ------------------------------------------------------------------
    # Applicable rules and resolution
    # ------------------------------------------------------------------
    @api.model
    def _vuma_applicable_regimes(self, company):
        if not company:
            return self.env['vuma.data.regime']
        profiles = self.env['vuma.company.compliance.profile'].search([
            ('company_id', '=', company.id), ('active', '=', True)])
        regimes = profiles.mapped('regime_ids')
        country = (
            company.country_id
            or profiles.mapped('jurisdiction_id')[:1]
            or self.env.company.country_id)
        baselines = self.env['vuma.data.regime'].search([
            ('active', '=', True), ('is_baseline', '=', True),
            '|', ('country_id', '=', country.id), ('country_id', '=', False),
        ])
        return (regimes | baselines).filtered('active')

    @api.model
    def _vuma_category_for_model(self, model_name):
        code = MODEL_CATEGORY_MAP.get(model_name)
        if not code:
            return self.env['vuma.data.category']
        return self.env['vuma.data.category'].search([('code', '=', code)], limit=1)

    @api.model
    def _vuma_resolve(self, company, category=None, model_name=None):
        """Resolve the strictest rule for a company/category/model."""
        regimes = self._vuma_applicable_regimes(company)
        if not regimes:
            return {}
        domain = [
            ('state', '=', 'approved'),
            ('regime_id', 'in', regimes.ids),
            '|', ('company_id', '=', False), ('company_id', '=', company.id),
            '|', ('effective_date', '=', False),
            ('effective_date', '<=', fields.Date.context_today(self)),
        ]
        if category:
            domain.append(('data_category_id', '=', category.id))
        if model_name:
            domain += ['|', ('target_model', '=', False), ('target_model', '=', model_name)]
        rules = self.search(domain)
        if model_name and not category:
            rules = rules.filtered(lambda r: not r.target_model or r.target_model == model_name)
        if not rules:
            return {}
        # Category-specific rules win over model-only rules.
        if category and model_name:
            with_cat = rules.filtered(lambda r: r.data_category_id == category)
            if with_cat:
                rules = with_cat
        retention_days = max(rules.mapped('retention_days') or [0])
        action = max(rules, key=lambda r: ACTION_PRIORITY.get(r.action, 0)).action
        encryption = max(
            rules, key=lambda r: ENCRYPTION_PRIORITY.get(r.encryption_level, 0)
        ).encryption_level
        access = max(
            rules, key=lambda r: ACCESS_PRIORITY.get(r.access_level, 0)).access_level
        strongest_retain = rules.filtered(lambda r: r.action == 'retain')
        if strongest_retain:
            action = 'retain'
        residency = rules.filtered('residency_region').mapped('residency_region')
        return {
            'rule_ids': rules.ids,
            'rules': rules,
            'retention_days': retention_days,
            'action': action,
            'encryption_level': encryption,
            'access_level': access,
            'residency_region': residency[0] if residency else False,
            'immutable': any(rules.mapped('immutable')),
            'backup_retention_days': max(rules.mapped('backup_retention_days') or [0]),
            'block_early_disposal': any(rules.mapped('block_early_disposal')),
            'mandatory': any(rules.mapped('mandatory')),
        }

    @api.model
    def _vuma_record_start_date(self, record, date_field):
        value = record[date_field] if date_field in record._fields else None
        if not value:
            value = record.create_date
        if hasattr(value, 'date'):
            value = value.date()
        return value

    @api.model
    def _vuma_guard_records(self, records, action='delete'):
        if not records or self.env.context.get('vuma_retention_override'):
            return
        for record in records:
            company = getattr(record, 'company_id', False) or self.env.company
            category = self._vuma_category_for_model(record._name)
            resolved = self._vuma_resolve(company, category=category, model_name=record._name)
            if not resolved:
                continue
            if self.env['vuma.legal.hold']._vuma_is_held(record, category=category):
                raise UserError(_(
                    'Record %(name)s is under an active legal hold and cannot be %(action)s.',
                    name=record.display_name, action=action))
            if not resolved['block_early_disposal']:
                continue
            rules = resolved['rules']
            date_field = rules[:1].date_field or 'create_date'
            start = self._vuma_record_start_date(record, date_field)
            if resolved['action'] == 'retain':
                raise UserError(_(
                    'Retention rule %(rule)s requires this record to be retained indefinitely.',
                    rule=rules[:1].name))
            end = start + timedelta(days=resolved['retention_days'])
            if end > fields.Date.context_today(self) and action in ('delete', 'anonymise'):
                raise UserError(_(
                    'Retention rule %(rule)s requires %(name)s to be kept until %(end)s '
                    'before it can be %(action)s.',
                    rule=rules[:1].name, name=record.display_name,
                    end=end, action=action))


class VumaLegalHold(models.Model):
    _name = 'vuma.legal.hold'
    _description = 'Legal / Regulatory Hold'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(string='Hold', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    scope = fields.Selection(
        [('record', 'Specific Record'), ('partner', 'Partner / Customer'),
         ('category', 'Whole Data Category')],
        string='Scope', required=True, default='record')
    record_model = fields.Char(string='Record Model')
    record_id = fields.Integer(string='Record ID')
    partner_id = fields.Many2one('res.partner', string='Partner')
    category_id = fields.Many2one('vuma.data.category', string='Data Category')
    reason = fields.Text(string='Reason', required=True)
    authority = fields.Char(string='Authority / Court / Regulator')
    case_reference = fields.Char(string='Case / Reference')
    date_from = fields.Date(
        string='From', default=fields.Date.context_today, required=True)
    date_to = fields.Date(string='To / Expected Release')
    state = fields.Selection(
        [('active', 'Active'), ('released', 'Released')],
        string='Status', default='active', required=True, tracking=True)
    released_by_id = fields.Many2one('res.users', string='Released By', readonly=True)
    released_date = fields.Date(string='Released On', readonly=True)
    notes = fields.Text(string='Notes')

    def action_release(self):
        self.write({
            'state': 'released',
            'released_by_id': self.env.user.id,
            'released_date': fields.Date.context_today(self),
        })
        return True

    @api.model
    def _vuma_is_held(self, record, category=None):
        today = fields.Date.context_today(self)
        holds = self.search([
            ('state', '=', 'active'),
            '|', ('date_from', '=', False), ('date_from', '<=', today),
            '|', ('date_to', '=', False), ('date_to', '>=', today),
        ])
        if not holds:
            return False
        for hold in holds:
            if hold.scope == 'record':
                if hold.record_model == record._name and hold.record_id == record.id:
                    return True
            elif hold.scope == 'partner':
                partner = record if record._name == 'res.partner' else getattr(
                    record, 'partner_id', False)
                if hold.partner_id and partner and partner.id == hold.partner_id.id:
                    return True
            elif hold.scope == 'category':
                cat = category or self.env['vuma.storage.rule']._vuma_category_for_model(
                    record._name)
                if hold.category_id and cat and hold.category_id.id == cat.id:
                    return True
        return False


class ResCompany(models.Model):
    _inherit = 'res.company'

    vuma_storage_region = fields.Char(string='Data Storage Region')
    vuma_encryption_at_rest = fields.Selection(
        ENCRYPTION_LEVELS, string='Encryption at Rest Level', default='none')
    vuma_backup_immutable = fields.Boolean(string='Immutable Off-site Backups')
    vuma_backup_retention_days = fields.Integer(
        string='Backup Retention (days)', default=14)
    vuma_compliance_profile_ids = fields.One2many(
        'vuma.company.compliance.profile', 'company_id', string='Compliance Profiles')


class VumaStorageAudit(models.TransientModel):
    _name = 'vuma.storage.audit'
    _description = 'Storage Control Audit'

    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    line_ids = fields.One2many('vuma.storage.audit.line', 'audit_id', string='Checks')
    gap_count = fields.Integer(string='Gaps', readonly=True)

    def action_scan(self):
        self.ensure_one()
        self.line_ids.unlink()
        company = self.company_id
        regimes = self.env['vuma.storage.rule']._vuma_applicable_regimes(company)
        rules = self.env['vuma.storage.rule'].search([
            ('state', '=', 'approved'),
            ('regime_id', 'in', regimes.ids),
            '|', ('company_id', '=', False), ('company_id', '=', company.id),
        ])
        gaps = 0
        for rule in rules:
            checks = []
            req_enc = ENCRYPTION_PRIORITY.get(rule.encryption_level, 0)
            have_enc = ENCRYPTION_PRIORITY.get(company.vuma_encryption_at_rest, 0)
            if req_enc > 0:
                checks.append((
                    _('Encryption %s', rule.encryption_level),
                    _('Company: %s', company.vuma_encryption_at_rest or 'none'),
                    have_enc >= req_enc))
            if rule.residency_region:
                checks.append((
                    _('Storage region %s', rule.residency_region),
                    _('Company: %s', company.vuma_storage_region or 'not set'),
                    (company.vuma_storage_region or '').lower()
                    == (rule.residency_region or '').lower()))
            if rule.immutable:
                checks.append((
                    _('Immutable backups'),
                    _('Company: %s', 'yes' if company.vuma_backup_immutable else 'no'),
                    company.vuma_backup_immutable))
            if rule.backup_retention_days:
                checks.append((
                    _('Backup retention >= %s days', rule.backup_retention_days),
                    _('Company: %s days', company.vuma_backup_retention_days),
                    (company.vuma_backup_retention_days or 0) >= rule.backup_retention_days))
            for requirement, configured, compliant in checks:
                if not compliant:
                    gaps += 1
                self.env['vuma.storage.audit.line'].create({
                    'audit_id': self.id,
                    'rule_id': rule.id,
                    'category_id': rule.data_category_id.id,
                    'requirement': requirement,
                    'configured': configured,
                    'compliant': compliant,
                })
        self.gap_count = gaps
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }


class VumaStorageAuditLine(models.TransientModel):
    _name = 'vuma.storage.audit.line'
    _description = 'Storage Audit Line'
    _order = 'compliant, id'

    audit_id = fields.Many2one('vuma.storage.audit', required=True, ondelete='cascade')
    rule_id = fields.Many2one('vuma.storage.rule', string='Rule')
    category_id = fields.Many2one('vuma.data.category', string='Category')
    requirement = fields.Char(string='Requirement')
    configured = fields.Char(string='Configured')
    compliant = fields.Boolean(string='Compliant')
