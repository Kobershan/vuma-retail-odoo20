# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class VumaPulseCredentialsWizard(models.TransientModel):
    _name = 'vuma.pulse.credentials.wizard'
    _description = 'Create or reset a Vuma Pulse customer shop login'

    partner_id = fields.Many2one('res.partner', string='Customer', required=True, readonly=True)
    connection_id = fields.Many2one(
        'vuma.pulse.connection', string='Vuma Pulse Connection',
        compute='_compute_connection', readonly=True)
    login = fields.Char(
        string='Shop Username or Email', required=True,
        help="The customer types this at the supplier's Vuma Pulse shop login screen.")
    password = fields.Char(string='Password', required=True)
    confirm_password = fields.Char(string='Confirm Password', required=True)

    @api.depends('partner_id')
    def _compute_connection(self):
        Connection = self.env['vuma.pulse.connection']
        for wizard in self:
            company = wizard.partner_id.company_id or self.env.company
            wizard.connection_id = Connection._vuma_find_for_company(company)

    def action_save(self):
        self.ensure_one()
        if not self.login or not self.login.strip():
            raise UserError(_("Enter a username or email address for the customer."))
        if len(self.password or '') < 6:
            raise UserError(_("The password must be at least 6 characters."))
        if self.password != self.confirm_password:
            raise UserError(_("The two passwords do not match."))
        partner = self.partner_id
        connection = self.connection_id
        if not connection:
            raise UserError(_(
                "No active Vuma Pulse connection is configured for %s's company.",
                partner.company_id.name or self.env.company.name))
        if not partner.vuma_pulse_last_synced:
            raise UserError(_(
                "Sync '%s' to Vuma Pulse first: tick 'Vuma Pulse Customer', then run "
                "Sync Catalogue & Customers on the connection.", partner.name))
        connection.set_customer_credentials(partner.id, self.login.strip(), self.password)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _("Vuma Pulse login saved"),
                'message': _(
                    "The customer can now sign in at the shop with username '%s'.",
                    self.login.strip()),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
