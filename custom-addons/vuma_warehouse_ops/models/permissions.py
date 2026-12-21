# -*- coding: utf-8 -*-
"""Per-user Vuma app permissions.

Managers can tick the warehouse apps a user may open.  The stock take switch
is separate so a person can help with receiving without being allowed to count
stock.
"""
from odoo import _, api, fields, models


class VumaWarehousePermission(models.Model):
    _name = 'vuma.warehouse.permission'
    _description = 'Vuma App Permission'
    _order = 'user_name, id'
    _rec_name = 'user_id'

    user_id = fields.Many2one(
        'res.users', string='User', required=True, ondelete='cascade',
        index=True)
    user_name = fields.Char(
        related='user_id.name', string='Name', store=True, readonly=True)
    login = fields.Char(
        related='user_id.login', string='Login', store=True, readonly=True)
    receiving = fields.Boolean(
        string='Receiving',
        help='Can use the receiving app and record goods received issues.')
    picking = fields.Boolean(
        string='Picking', help='Can use the picking app.')
    dispatch = fields.Boolean(
        string='Dispatch', help='Can capture POD deliveries in the dispatch app.')
    stocktake = fields.Boolean(
        string='Stock take',
        help='Can create stock takes, capture blind counts and submit '
             'first and second counts.')

    _user_uniq = models.Constraint(
        'unique(user_id)',
        'A user can only have one Vuma app permission row.')

    @api.model
    def _vuma_sync_users(self, users=None):
        """Create missing permission rows for internal users.

        Existing rows are never changed, so a permission a manager has
        switched off stays off after an upgrade.
        """
        Permission = self.sudo()
        if users is None:
            users = self.env['res.users'].sudo().with_context(
                active_test=False).search([('share', '=', False)])
        existing = set(Permission.search([
            ('user_id', 'in', users.ids)]).mapped('user_id').ids)
        vals_list = []
        for user in users:
            if user.id in existing or user.share:
                continue
            staff = user.has_group(
                'vuma_warehouse_ops.group_vuma_warehouse_staff')
            vals_list.append({
                'user_id': user.id,
                'receiving': staff,
                'picking': staff,
                'dispatch': staff,
                'stocktake': staff,
            })
        if vals_list:
            Permission.create(vals_list)
        return len(vals_list)

    def action_vuma_sync_users(self):
        created = self._vuma_sync_users()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('%s user permission row(s) created.', created),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        if 'vuma.warehouse.permission' in self.env:
            self.env['vuma.warehouse.permission'].sudo()._vuma_sync_users(
                users.filtered(lambda user: not user.share))
        return users
