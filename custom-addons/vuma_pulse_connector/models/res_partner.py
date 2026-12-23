# -*- coding: utf-8 -*-
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_pulse_enabled = fields.Boolean(
        string='Vuma Pulse Customer', default=False, copy=False,
        help="Tick to sync this customer to Vuma Pulse so they can order in the supplier's shop. "
             "Archive or untick to remove their shop access on the next sync.")
    vuma_pulse_payment_mode = fields.Selection(
        [('account', 'On Account'), ('cod', 'Cash on Delivery')],
        string='Vuma Pulse Payment Mode', default='account', required=True,
        help="How this customer pays for Vuma Pulse shop orders. On Account uses their normal "
             "payment terms, credit limit and credit hold; Cash on Delivery is collected on "
             "delivery or pickup.")
    vuma_pulse_last_synced = fields.Datetime(
        string='Vuma Pulse Last Synced', readonly=True, copy=False)

    def action_vuma_pulse_credentials(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Vuma Pulse Shop Login',
            'res_model': 'vuma.pulse.credentials.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_partner_id': self.id,
                'default_login': self.email or self.ref or '',
            },
        }
