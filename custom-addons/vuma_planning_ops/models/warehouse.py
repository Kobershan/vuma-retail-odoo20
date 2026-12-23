# -*- coding: utf-8 -*-
"""Bin slotting, directed putaway and pallet control."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockLocation(models.Model):
    _inherit = 'stock.location'

    vuma_zone = fields.Char(string='Zone')
    vuma_aisle = fields.Char(string='Aisle')
    vuma_rack = fields.Char(string='Rack')
    vuma_bin = fields.Char(string='Bin')
    vuma_pick_sequence = fields.Integer(
        string='Pick Sequence', default=1000,
        help='Lower numbers are picked first when building a pick path.')
    vuma_capacity = fields.Float(string='Capacity (units)')


class VumaPutawayRule(models.Model):
    _name = 'vuma.putaway.rule'
    _description = 'Vuma Putaway Rule'
    _order = 'sequence, id'

    name = fields.Char(string='Rule', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string='Product')
    product_category_id = fields.Many2one('product.category', string='Product Category')
    location_id = fields.Many2one(
        'stock.location', string='Receiving Location', required=True,
        domain="[('usage', '=', 'internal')]",
        help='Putaway applies when a move lands in this location or its children.')
    dest_location_id = fields.Many2one(
        'stock.location', string='Putaway Location', required=True,
        domain="[('usage', '=', 'internal')]")
    active = fields.Boolean(default=True)

    @api.constrains('dest_location_id', 'company_id')
    def _check_company(self):
        for rule in self:
            if rule.dest_location_id.company_id and \
                    rule.dest_location_id.company_id != rule.company_id:
                raise UserError(_('Putaway location belongs to another company.'))

    def _match(self, product, base_location):
        for rule in self.filtered('active'):
            if rule.location_id != base_location and \
                    rule.location_id not in base_location.child_internal_location_ids:
                continue
            if rule.product_id and rule.product_id != product:
                continue
            if rule.product_category_id and rule.product_category_id != product.categ_id:
                continue
            return rule
        return False


class VumaPutawayWizard(models.TransientModel):
    _name = 'vuma.putaway.wizard'
    _description = 'Apply Directed Putaway'

    picking_id = fields.Many2one('stock.picking', string='Transfer', required=True)
    line_ids = fields.One2many(
        'vuma.putaway.wizard.line', 'wizard_id', string='Suggestions')
    apply = fields.Boolean(string='Apply Suggestions', default=False)

    def action_suggest(self):
        self.ensure_one()
        self.line_ids.unlink()
        rules = self.env['vuma.putaway.rule'].search([
            ('company_id', '=', self.picking_id.company_id.id)])
        for move in self.picking_id.move_ids:
            if move.location_dest_id.usage != 'internal':
                continue
            rule = rules._match(move.product_id, move.location_dest_id)
            if not rule:
                continue
            self.env['vuma.putaway.wizard.line'].create({
                'wizard_id': self.id,
                'move_id': move.id,
                'product_id': move.product_id.id,
                'quantity': move.product_qty,
                'current_location_id': move.location_dest_id.id,
                'suggested_location_id': rule.dest_location_id.id,
                'rule_id': rule.id,
            })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_apply(self):
        self.ensure_one()
        count = 0
        for line in self.line_ids:
            line.move_id.write({'location_dest_id': line.suggested_location_id.id})
            for move_line in line.move_id.move_line_ids:
                move_line.location_dest_id = line.suggested_location_id
            count += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Putaway applied'),
                'message': _('%s move(s) redirected.', count),
                'type': 'success',
            },
        }


class VumaPutawayWizardLine(models.TransientModel):
    _name = 'vuma.putaway.wizard.line'
    _description = 'Putaway Suggestion'

    wizard_id = fields.Many2one(
        'vuma.putaway.wizard', required=True, ondelete='cascade')
    move_id = fields.Many2one('stock.move', string='Move')
    product_id = fields.Many2one('product.product', string='Product')
    quantity = fields.Float(string='Quantity')
    current_location_id = fields.Many2one('stock.location', string='Current')
    suggested_location_id = fields.Many2one('stock.location', string='Suggested')
    rule_id = fields.Many2one('vuma.putaway.rule', string='Rule')


class StockPackage(models.Model):
    _inherit = 'stock.package'

    vuma_pallet_code = fields.Char(string='Pallet / LPN Code', index=True)
    vuma_pallet_state = fields.Selection(
        [('open', 'Open'), ('closed', 'Closed'), ('shipped', 'Shipped')],
        string='Pallet Status', default='open', required=True)
    vuma_sealed = fields.Boolean(string='Sealed')

    def action_close_pallet(self):
        self.write({'vuma_pallet_state': 'closed', 'vuma_sealed': True})
        return True

    def action_ship_pallet(self):
        self.write({'vuma_pallet_state': 'shipped'})
        return True

    def action_reopen_pallet(self):
        self.write({'vuma_pallet_state': 'open', 'vuma_sealed': False})
        return True
