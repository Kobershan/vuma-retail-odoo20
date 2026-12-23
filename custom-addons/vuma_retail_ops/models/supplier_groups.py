# -*- coding: utf-8 -*-
"""Supplier groups: the supplier-side mirror of Customer Groups.

Only the group storage is new; membership is a many2many with ``res.partner``
so the same suppliers remain shared across Trade Rite and Siyaya DC.  The
model exposes the same board API as ``vuma.customer.group`` so the reusable
drag-and-drop board, quick-create box, allocation wizard and bulk list actions
work the same way for suppliers.
"""
from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class VumaSupplierGroup(models.Model):
    _name = 'vuma.supplier.group'
    _description = 'Supplier Group'
    _order = 'sequence, name'

    name = fields.Char(string='Group Name', required=True)
    code = fields.Char(string='Code', index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)
    discount_percent = fields.Float(
        string='Default Rebate / Discount (%)', digits=(5, 2),
        help="Suggested rebate or discount for suppliers in this group. "
             "The actual supplier rebates and discounts are captured on the "
             "supplier record.")
    description = fields.Text(string='Description')
    partner_ids = fields.Many2many(
        'res.partner', 'vuma_supplier_group_partner_rel',
        'group_id', 'partner_id', string='Suppliers')
    partner_count = fields.Integer(
        string='Suppliers', compute='_compute_partner_count')

    @api.depends('partner_ids')
    def _compute_partner_count(self):
        for group in self:
            group.partner_count = len(group.partner_ids)

    @api.constrains('discount_percent')
    def _check_discount_percent(self):
        for group in self:
            if not 0.0 <= group.discount_percent <= 100.0:
                raise ValidationError(_(
                    'A supplier group discount must be between 0 and 100%%.'))

    # ------------------------------------------------------------------
    # Group allocation helpers: form button, bulk wizard and drag/drop board
    # ------------------------------------------------------------------
    def action_vuma_allocate_suppliers(self):
        self.ensure_one()
        return self.env['vuma.supplier.group.allocate.wizard']._vuma_open_wizard(
            group_id=self.id, mode='add')

    @api.model
    def _vuma_board_card(self, partner, group_names_by_id):
        supplier_type_label = dict(
            partner._fields['vuma_supplier_type'].selection).get(
                partner.vuma_supplier_type, '') \
            if 'vuma_supplier_type' in partner._fields else ''
        meta_parts = [
            partner.city,
            partner.vuma_buying_group_name
            if partner.vuma_supplier_type == 'buying_group'
            else supplier_type_label,
            partner.vuma_company_id.name if partner.vuma_company_id else '',
        ]
        return {
            'id': partner.id,
            'name': partner.name or '',
            'ref': partner.ref or '',
            'email': partner.email or '',
            'phone': partner.phone or '',
            'city': partner.city or '',
            'supplier_type': partner.vuma_supplier_type or '',
            'buying_group': partner.vuma_buying_group_name or '',
            'company': partner.vuma_company_id.name
            if partner.vuma_company_id else '',
            'meta': ' · '.join(part for part in meta_parts if part),
            'group_ids': [
                gid for gid in partner.vuma_supplier_group_ids.ids
                if gid in group_names_by_id],
            'group_names': [
                group_names_by_id[g.id]
                for g in partner.vuma_supplier_group_ids
                if g.id in group_names_by_id],
        }

    @api.model
    def vuma_group_board_snapshot(self, search=None, limit=500):
        """Data for the drag-and-drop Supplier Groups Board."""
        self.check_access('read')
        search = (search or '').strip()
        try:
            limit = max(25, min(int(limit or 500), 2000))
        except (TypeError, ValueError):
            limit = 500
        Partner = self.env['res.partner'].sudo()
        domain = [
            ('active', '=', True),
            ('supplier_rank', '>', 0),
            ('parent_id', '=', False),
        ]
        if search:
            domain += [
                '|', '|', '|', '|', '|',
                ('name', 'ilike', search),
                ('ref', 'ilike', search),
                ('email', 'ilike', search),
                ('phone', 'ilike', search),
                ('city', 'ilike', search),
                ('street', 'ilike', search),
            ]
        total_count = Partner.search_count(domain)
        partners = Partner.search(domain, order='name, id', limit=limit)
        groups = self.search([], order='sequence, name, id')
        group_names_by_id = {group.id: group.name for group in groups}
        group_cards = {group.id: [] for group in groups}
        ungrouped = []
        for partner in partners:
            card = self._vuma_board_card(partner, group_names_by_id)
            if not card['group_ids']:
                ungrouped.append(card)
            for group_id in card['group_ids']:
                group_cards[group_id].append(card)
        return {
            'groups': [{
                'id': group.id,
                'name': group.name,
                'code': group.code or '',
                'description': group.description or '',
                'discount_percent': group.discount_percent or 0.0,
                'meta': (
                    _('%s%% suggested discount', group.discount_percent)
                    if group.discount_percent else ''),
                'partner_count': len(group_cards[group.id]),
                'count': len(group_cards[group.id]),
                'suppliers': group_cards[group.id],
                'items': group_cards[group.id],
            } for group in groups],
            'ungrouped': ungrouped,
            'total_suppliers': total_count,
            'shown_suppliers': len(partners),
            'total_items': total_count,
            'shown_items': len(partners),
            'truncated': total_count > len(partners),
            'limit': limit,
            'search': search,
        }

    @api.model
    def vuma_group_drop_supplier(self, partner_id, target_group_id=None,
                                 source_group_id=None):
        """Move/add/remove a supplier between groups from the board."""
        self.check_access('write')
        Partner = self.env['res.partner']
        partner = Partner.browse(int(partner_id or 0)).exists()
        if not partner:
            raise ValidationError(_('Supplier not found.'))
        if partner.supplier_rank <= 0:
            raise ValidationError(_(
                'Only suppliers can be allocated to a supplier group.'))
        target_group = None
        if target_group_id:
            target_group = self.browse(int(target_group_id)).exists()
            if not target_group:
                raise ValidationError(_('Target supplier group not found.'))
        source_group = None
        if source_group_id:
            source_group = self.browse(int(source_group_id)).exists()
        if target_group:
            if source_group and source_group != target_group \
                    and partner in source_group.partner_ids:
                source_group.write(
                    {'partner_ids': [Command.unlink(partner.id)]})
            if partner not in target_group.partner_ids:
                target_group.write(
                    {'partner_ids': [Command.link(partner.id)]})
            return {
                'ok': True,
                'partner_id': partner.id,
                'group_id': target_group.id,
                'message': _('%s allocated to %s.',
                             partner.display_name, target_group.name),
            }
        groups = self.with_context(active_test=False).search([
            ('partner_ids', 'in', partner.id),
        ])
        for group in groups:
            group.write({'partner_ids': [Command.unlink(partner.id)]})
        return {
            'ok': True,
            'partner_id': partner.id,
            'group_id': False,
            'message': _('%s removed from all supplier groups.',
                         partner.display_name),
        }

    @api.model
    def vuma_group_drop_suppliers(self, partner_ids, target_group_id=None,
                                  source_group_id=None):
        """Batch version of ``vuma_group_drop_supplier`` for multi-card drags."""
        self.check_access('write')
        ids = []
        for item in partner_ids or []:
            try:
                ids.append(int(item))
            except (TypeError, ValueError):
                continue
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise ValidationError(_(
                'Select at least one supplier to allocate.'))
        Partner = self.env['res.partner']
        partners = Partner.browse(ids).exists()
        if not partners:
            raise ValidationError(_('The selected suppliers were not found.'))
        wrong = partners.filtered(lambda partner: partner.supplier_rank <= 0)
        if wrong:
            raise ValidationError(_(
                'Only suppliers can be allocated to a supplier group: %s',
                ', '.join(wrong.mapped('display_name'))))
        target_group = None
        if target_group_id:
            target_group = self.browse(int(target_group_id)).exists()
            if not target_group:
                raise ValidationError(_('Target supplier group not found.'))
        source_group = None
        if source_group_id:
            source_group = self.browse(int(source_group_id)).exists()
        if target_group:
            commands = []
            if source_group and source_group != target_group:
                commands.append(Command.unlink(source_group.id))
            commands.append(Command.link(target_group.id))
            partners.write({'vuma_supplier_group_ids': commands})
            message = _(
                '%(count)s supplier(s) allocated to %(group)s.',
                count=len(partners), group=target_group.name)
        else:
            partners.write({'vuma_supplier_group_ids': [Command.clear()]})
            message = _(
                '%(count)s supplier(s) removed from all supplier groups.',
                count=len(partners))
        return {'ok': True, 'updated': len(partners), 'message': message}

    @api.model
    def vuma_board_quick_create(self, name):
        self.check_access('create')
        name = (name or '').strip()
        if not name:
            raise ValidationError(_('Enter a group name first.'))
        existing = self.search([('name', '=ilike', name)], limit=1)
        if existing:
            return {
                'id': existing.id,
                'existing': True,
                'message': _('%s already exists.', existing.name),
            }
        group = self.create({'name': name})
        return {
            'id': group.id,
            'existing': False,
            'message': _('Supplier group %s created.', group.name),
        }


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_supplier_group_ids = fields.Many2many(
        'vuma.supplier.group', 'vuma_supplier_group_partner_rel',
        'partner_id', 'group_id', string='Supplier Groups')
