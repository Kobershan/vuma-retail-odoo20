# -*- coding: utf-8 -*-
"""QC inspections, batch release, NCR/CAPA and recall workflow."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


QC_TYPES = [
    ('incoming', 'Incoming Receipt'),
    ('outgoing', 'Outgoing Dispatch'),
    ('production', 'Production / Repack'),
    ('cold_chain', 'Cold Chain'),
    ('other', 'Other'),
]

NCR_SOURCES = [
    ('qc', 'QC Inspection'),
    ('supplier', 'Supplier'),
    ('customer', 'Customer Complaint'),
    ('cold_chain', 'Cold Chain'),
    ('damage', 'Damage'),
    ('other', 'Other'),
]


class VumaQcTemplate(models.Model):
    _name = 'vuma.qc.template'
    _description = 'QC Checklist Template'
    _order = 'name'

    name = fields.Char(string='Template', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', default=lambda self: self.env.company)
    inspection_type = fields.Selection(
        QC_TYPES, string='Inspection Type', required=True, default='incoming')
    product_category_id = fields.Many2one(
        'product.category', string='Product Category (optional)')
    active = fields.Boolean(default=True)
    line_ids = fields.One2many(
        'vuma.qc.template.line', 'template_id', string='Checks', copy=True)
    notes = fields.Text(string='Instructions')


class VumaQcTemplateLine(models.Model):
    _name = 'vuma.qc.template.line'
    _description = 'QC Checklist Line'
    _order = 'sequence, id'

    template_id = fields.Many2one(
        'vuma.qc.template', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Check', required=True)
    check_type = fields.Selection(
        [('boolean', 'Pass / Fail'), ('numeric', 'Numeric Range'),
         ('text', 'Text Observation')],
        string='Type', required=True, default='boolean')
    min_value = fields.Float(string='Minimum')
    max_value = fields.Float(string='Maximum')
    required = fields.Boolean(string='Required', default=True)


class VumaQcInspection(models.Model):
    _name = 'vuma.qc.inspection'
    _description = 'QC Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state',)

    name = fields.Char(
        string='Inspection', default=lambda self: _('New'), readonly=True,
        copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    template_id = fields.Many2one(
        'vuma.qc.template', string='Checklist', required=True,
        domain="[('company_id', '=', company_id)]")
    inspection_type = fields.Selection(
        QC_TYPES, string='Inspection Type', required=True, default='incoming')
    partner_id = fields.Many2one('res.partner', string='Partner')
    picking_id = fields.Many2one('stock.picking', string='Transfer')
    product_id = fields.Many2one('product.product', string='Product', required=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch')
    quantity = fields.Float(string='Quantity', default=1.0)
    inspector_id = fields.Many2one(
        'res.users', string='Inspector', default=lambda self: self.env.user)
    date = fields.Datetime(
        string='Inspected On', default=fields.Datetime.now, required=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('in_progress', 'In Progress'),
         ('passed', 'Passed'), ('failed', 'Failed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)
    line_ids = fields.One2many(
        'vuma.qc.inspection.line', 'inspection_id', string='Results', copy=True)
    ncr_ids = fields.One2many('vuma.ncr', 'inspection_id', string='NCRs')
    notes = fields.Text(string='Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'vuma.qc.inspection') or _('New')
        inspections = super().create(vals_list)
        for inspection in inspections:
            if inspection.template_id and not inspection.line_ids:
                inspection.line_ids = [Command.create({
                    'template_line_id': line.id,
                    'name': line.name,
                    'check_type': line.check_type,
                    'min_value': line.min_value,
                    'max_value': line.max_value,
                }) for line in inspection.template_id.line_ids]
        return inspections

    def action_start(self):
        self.write({'state': 'in_progress'})
        return True

    def action_pass(self):
        for inspection in self:
            required = inspection.line_ids.filtered(
                lambda l: not l.template_line_id or l.template_line_id.required)
            failed = required.filtered(lambda l: not l.passed)
            if failed:
                raise UserError(_(
                    'Required checks have not passed: %s',
                    ', '.join(failed.mapped('name'))))
            inspection.state = 'passed'
            if inspection.lot_id:
                inspection.lot_id.vuma_qc_state = 'released'
                inspection.lot_id.message_post(body=_(
                    'Lot released by QC inspection %s.', inspection.name))
            self.env['vuma.audit.log'].log(
                inspection, 'approve', note='QC passed')
        return True

    def action_fail(self):
        for inspection in self:
            inspection.state = 'failed'
            if inspection.lot_id:
                inspection.lot_id.vuma_qc_state = 'hold'
                inspection.lot_id.message_post(body=_(
                    'Lot put on hold by QC inspection %s.', inspection.name))
            self.env['vuma.audit.log'].log(
                inspection, 'reject', note='QC failed')
        return True

    def action_create_ncr(self):
        self.ensure_one()
        ncr = self.env['vuma.ncr'].create({
            'name': _('NCR for %s', self.name),
            'company_id': self.company_id.id,
            'source': 'qc',
            'inspection_id': self.id,
            'partner_id': self.partner_id.id,
            'picking_id': self.picking_id.id,
            'product_id': self.product_id.id,
            'lot_id': self.lot_id.id,
            'quantity': self.quantity,
            'severity': 'major',
            'description': _('Failed QC inspection %s.', self.name),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'vuma.ncr',
            'res_id': ncr.id,
            'view_mode': 'form',
        }


class VumaQcInspectionLine(models.Model):
    _name = 'vuma.qc.inspection.line'
    _description = 'QC Inspection Result'
    _order = 'id'

    inspection_id = fields.Many2one(
        'vuma.qc.inspection', required=True, ondelete='cascade', index=True)
    template_line_id = fields.Many2one('vuma.qc.template.line', string='Checklist Line')
    name = fields.Char(string='Check', required=True)
    check_type = fields.Selection(
        [('boolean', 'Pass / Fail'), ('numeric', 'Numeric Range'),
         ('text', 'Text Observation')],
        string='Type', required=True, default='boolean')
    min_value = fields.Float(string='Minimum')
    max_value = fields.Float(string='Maximum')
    result_bool = fields.Boolean(string='Pass')
    result_num = fields.Float(string='Reading')
    result_text = fields.Char(string='Observation')
    passed = fields.Boolean(
        string='Passed', compute='_compute_passed', store=True)
    notes = fields.Char(string='Notes')

    @api.depends('check_type', 'result_bool', 'result_num', 'min_value',
                 'max_value', 'result_text')
    def _compute_passed(self):
        for line in self:
            if line.check_type == 'boolean':
                line.passed = bool(line.result_bool)
            elif line.check_type == 'numeric':
                line.passed = (
                    (not line.min_value or line.result_num >= line.min_value)
                    and (not line.max_value or line.result_num <= line.max_value))
            else:
                line.passed = bool(line.result_text)


class VumaNcr(models.Model):
    _name = 'vuma.ncr'
    _description = 'Non-Conformance Report'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'vuma.audit.mixin']
    _order = 'date desc, id desc'
    _vuma_audit_fields = ('state', 'severity')

    name = fields.Char(string='NCR', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    date = fields.Date(
        string='Raised On', default=fields.Date.context_today, required=True)
    source = fields.Selection(
        NCR_SOURCES, string='Source', required=True, default='qc')
    severity = fields.Selection(
        [('minor', 'Minor'), ('major', 'Major'), ('critical', 'Critical')],
        string='Severity', required=True, default='major')
    inspection_id = fields.Many2one('vuma.qc.inspection', string='Inspection')
    partner_id = fields.Many2one('res.partner', string='Supplier / Customer')
    picking_id = fields.Many2one('stock.picking', string='Transfer')
    product_id = fields.Many2one('product.product', string='Product')
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch')
    quantity = fields.Float(string='Affected Quantity')
    description = fields.Text(string='Problem Description', required=True)
    containment = fields.Text(string='Containment Action')
    root_cause = fields.Text(string='Root Cause')
    capa_action = fields.Text(string='Corrective / Preventive Action')
    owner_id = fields.Many2one(
        'res.users', string='Owner', default=lambda self: self.env.user)
    due_date = fields.Date(string='Due Date')
    verified_by_id = fields.Many2one('res.users', string='Verified By', readonly=True)
    verified_date = fields.Date(string='Verified On', readonly=True)
    verification_notes = fields.Text(string='Verification Notes')
    state = fields.Selection(
        [('draft', 'Draft'), ('open', 'Open'),
         ('investigating', 'Investigating'), ('corrective', 'Corrective Action'),
         ('closed', 'Closed'), ('cancelled', 'Cancelled')],
        string='Status', default='draft', required=True, tracking=True)

    def action_open(self):
        self.write({'state': 'open'})
        return True

    def action_investigate(self):
        for ncr in self:
            if not ncr.root_cause:
                raise UserError(_('Record the root cause before moving to corrective action.'))
            ncr.state = 'corrective'
        return True

    def action_close(self):
        for ncr in self:
            if not ncr.capa_action:
                raise UserError(_('Record the corrective action before closing.'))
            ncr.write({
                'state': 'closed',
                'verified_by_id': self.env.user.id,
                'verified_date': fields.Date.context_today(ncr),
            })
            self.env['vuma.audit.log'].log(ncr, 'approve', note='NCR closed')
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
        return True


class StockLot(models.Model):
    _inherit = 'stock.lot'

    vuma_qc_state = fields.Selection(
        [('pending', 'Pending QC'), ('released', 'Released'),
         ('hold', 'On Hold'), ('rejected', 'Rejected')],
        string='QC Status', default='released', required=True, tracking=True,
        index=True)
    vuma_qc_inspection_ids = fields.One2many(
        'vuma.qc.inspection', 'lot_id', string='QC Inspections')

    def action_qc_release(self):
        self.write({'vuma_qc_state': 'released'})
        return True

    def action_qc_hold(self):
        self.write({'vuma_qc_state': 'hold'})
        return True

    def action_qc_reject(self):
        self.write({'vuma_qc_state': 'rejected'})
        return True


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    vuma_qc_inspection_ids = fields.One2many(
        'vuma.qc.inspection', 'picking_id', string='QC Inspections')

    def button_validate(self):
        if (self.picking_type_code == 'outgoing'
                and not self.env.context.get('vuma_qc_override')):
            held = self.move_line_ids.filtered(
                lambda ml: ml.lot_id and ml.lot_id.vuma_qc_state in ('hold', 'rejected'))
            if held:
                raise UserError(_(
                    'Cannot validate delivery with lots on QC hold or rejected: %s. '
                    'Release the lot with a passed inspection or use the override.',
                    ', '.join(held.mapped('lot_id.name'))))
        return super().button_validate()
