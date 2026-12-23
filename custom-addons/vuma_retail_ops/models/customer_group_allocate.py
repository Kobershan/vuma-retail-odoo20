# -*- coding: utf-8 -*-
"""Allocate customers to a customer group from the group form or the customer list."""
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class VumaCustomerGroupAllocateWizard(models.TransientModel):
    _name = 'vuma.customer.group.allocate.wizard'
    _description = 'Allocate Customers to a Customer Group'

    group_id = fields.Many2one(
        'vuma.customer.group', string='Customer Group', required=True,
        domain="[('active', '=', True)]")
    mode = fields.Selection(
        [('add', 'Add to Group'), ('remove', 'Remove from Group')],
        string='Mode', default='add', required=True)
    partner_ids = fields.Many2many(
        'res.partner', 'vuma_customer_group_alloc_wizard_partner_rel',
        'wizard_id', 'partner_id', string='Customers to Allocate',
        domain="[('customer_rank', '>', 0), ('parent_id', '=', False)]")
    current_partner_ids = fields.Many2many(
        'res.partner', string='Customers Already in Group',
        compute='_compute_group_members')
    current_count = fields.Integer(
        string='In Group', compute='_compute_group_members')
    selection_count = fields.Integer(
        string='Selected', compute='_compute_selection_count')
    filter_area_id = fields.Many2one(
        'vuma.route.area', string='Filter by Area / Zone')
    filter_route_id = fields.Many2one(
        'vuma.route', string='Filter by Route')
    filter_company_id = fields.Many2one(
        'res.company', string='Filter by Upload Company')
    filter_text = fields.Char(
        string='Search Customers',
        placeholder='Name, debtor number, email, phone or city')

    @api.model
    def _vuma_open_wizard(self, partner_ids=None, group_id=None, mode='add'):
        partner_ids = list(partner_ids or [])
        if mode not in ('add', 'remove'):
            mode = 'add'
        return {
            'type': 'ir.actions.act_window',
            'name': _('Add Customers to Group') if mode == 'add' else _('Remove Customers from Group'),
            'res_model': self._name,
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_group_id': group_id,
                'default_partner_ids': partner_ids,
                'default_mode': mode,
            },
        }

    @api.model
    def default_get(self, fields_list):
        defaults = super().default_get(fields_list)
        ctx = self.env.context
        if not defaults.get('group_id'):
            group_id = ctx.get('default_group_id')
            if not group_id and ctx.get('active_model') == 'vuma.customer.group':
                group_id = ctx.get('active_id')
            if group_id:
                defaults['group_id'] = group_id
        if not defaults.get('partner_ids'):
            partner_ids = ctx.get('default_partner_ids')
            if partner_ids is None and ctx.get('active_model') == 'res.partner':
                partner_ids = ctx.get('active_ids') or []
            if partner_ids:
                if isinstance(partner_ids, (list, tuple)) and partner_ids \
                        and isinstance(partner_ids[0], (list, tuple)):
                    defaults['partner_ids'] = partner_ids
                else:
                    defaults['partner_ids'] = [Command.set(list(partner_ids))]
        defaults.setdefault('mode', ctx.get('default_mode') or 'add')
        return defaults

    @api.depends('group_id')
    def _compute_group_members(self):
        for wizard in self:
            members = wizard.group_id.partner_ids if wizard.group_id else self.env['res.partner']
            wizard.current_partner_ids = members
            wizard.current_count = len(members)

    @api.depends('partner_ids')
    def _compute_selection_count(self):
        for wizard in self:
            wizard.selection_count = len(wizard.partner_ids)

    def _vuma_reload_action(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Allocate Customers'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_load_candidates(self):
        """Load customers matching the optional area/route/company/search filters."""
        self.ensure_one()
        Partner = self.env['res.partner'].sudo()
        domain = [
            ('active', '=', True),
            ('customer_rank', '>', 0),
            ('parent_id', '=', False),
        ]
        if self.filter_area_id:
            domain.append(('vuma_area_id', '=', self.filter_area_id.id))
        if self.filter_route_id:
            domain.append(('vuma_route_id', '=', self.filter_route_id.id))
        if self.filter_company_id:
            domain.append(('vuma_company_id', '=', self.filter_company_id.id))
        text = (self.filter_text or '').strip()
        if text:
            domain += [
                '|', '|', '|', '|',
                ('name', 'ilike', text),
                ('ref', 'ilike', text),
                ('email', 'ilike', text),
                ('phone', 'ilike', text),
                ('city', 'ilike', text),
            ]
        partners = Partner.search(domain, order='name, id', limit=2000)
        self.partner_ids = [Command.set(partners.ids)]
        return self._vuma_reload_action()

    def _vuma_apply(self, action):
        self.ensure_one()
        if not self.group_id:
            raise UserError(_('Choose the customer group first.'))
        if not self.partner_ids:
            raise UserError(_('Select at least one customer.'))
        non_customers = self.partner_ids.filtered(lambda p: p.customer_rank <= 0)
        if non_customers:
            raise UserError(_(
                'Only customers can be allocated to a customer group: %s',
                ', '.join(non_customers.mapped('display_name'))))
        commands = [
            Command.link(partner.id) if action == 'add' else Command.unlink(partner.id)
            for partner in self.partner_ids
        ]
        self.group_id.write({'partner_ids': commands})
        count = len(self.partner_ids)
        message = (
            _('%s customer(s) added to %s.', count, self.group_id.name)
            if action == 'add' else
            _('%s customer(s) removed from %s.', count, self.group_id.name)
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Customer Group Updated'),
                'message': message,
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_add_selected(self):
        return self._vuma_apply('add')

    def action_remove_selected(self):
        return self._vuma_apply('remove')
