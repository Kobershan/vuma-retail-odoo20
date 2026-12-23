# -*- coding: utf-8 -*-
"""Month-end close checklist."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaCloseTemplate(models.Model):
    _name = 'vuma.close.template'
    _description = 'Close Checklist Template'
    _order = 'name'

    name = fields.Char(string='Template', required=True)
    company_id = fields.Many2one('res.company', string='Company')
    active = fields.Boolean(default=True)
    line_ids = fields.One2many(
        'vuma.close.template.line', 'template_id', string='Tasks', copy=True)


class VumaCloseTemplateLine(models.Model):
    _name = 'vuma.close.template.line'
    _description = 'Close Checklist Template Line'
    _order = 'sequence, id'

    template_id = fields.Many2one(
        'vuma.close.template', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Task', required=True)
    blocker = fields.Boolean(string='Blocking', default=True)


class VumaClosePeriod(models.Model):
    _name = 'vuma.close.period'
    _description = 'Month-End Close Period'
    _inherit = ['mail.thread', 'vuma.audit.mixin']
    _order = 'date_from desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(string='Close Period', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)
    template_id = fields.Many2one(
        'vuma.close.template', string='Checklist Template',
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]")
    due_date = fields.Date(string='Close Due Date')
    state = fields.Selection(
        [('open', 'Open'), ('in_progress', 'In Progress'),
         ('closed', 'Closed'), ('cancelled', 'Cancelled')],
        string='Status', default='open', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.close.line', 'period_id', string='Checklist', copy=False)
    progress = fields.Float(
        string='Progress %', compute='_compute_progress', store=True)

    @api.depends('line_ids.done')
    def _compute_progress(self):
        for period in self:
            total = len(period.line_ids)
            done = len(period.line_ids.filtered('done'))
            period.progress = (done * 100.0 / total) if total else 0.0

    def action_load_template(self):
        for period in self:
            if period.line_ids:
                period.line_ids.unlink()
            template = period.template_id or self.env['vuma.close.template'].search([
                '|', ('company_id', '=', False),
                ('company_id', '=', period.company_id.id)], limit=1)
            lines = []
            if template:
                for line in template.line_ids:
                    lines.append((0, 0, {
                        'sequence': line.sequence,
                        'name': line.name,
                        'blocker': line.blocker,
                    }))
            period.line_ids = lines
        return True

    def action_start(self):
        for period in self:
            if not period.line_ids:
                period.action_load_template()
            period.state = 'in_progress'
        return True

    def action_close(self):
        for period in self:
            blockers = period.line_ids.filtered(
                lambda l: l.blocker and not l.done)
            if blockers:
                raise UserError(_(
                    'Complete the blocking close tasks first: %s',
                    ', '.join(blockers.mapped('name'))))
            period.state = 'closed'
            self.env['vuma.audit.log'].log(period, 'approve', note='Period closed')
        return True


class VumaCloseLine(models.Model):
    _name = 'vuma.close.line'
    _description = 'Close Checklist Line'
    _order = 'sequence, id'

    period_id = fields.Many2one(
        'vuma.close.period', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Task', required=True)
    blocker = fields.Boolean(string='Blocking', default=False)
    owner_id = fields.Many2one('res.users', string='Owner')
    done = fields.Boolean(string='Done')
    done_by_id = fields.Many2one('res.users', string='Done By', readonly=True)
    done_date = fields.Datetime(string='Done On', readonly=True)
    notes = fields.Text(string='Notes')

    def write(self, vals):
        if vals.get('done'):
            vals.setdefault('done_by_id', self.env.user.id)
            vals.setdefault('done_date', fields.Datetime.now())
        return super().write(vals)
