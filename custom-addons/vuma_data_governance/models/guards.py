# -*- coding: utf-8 -*-
"""Enforce retention and legal holds on unlink/anonymisation of key models."""
from odoo import models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def unlink(self):
        self.env['vuma.storage.rule'].sudo()._vuma_guard_records(self, 'delete')
        return super().unlink()


class AccountMove(models.Model):
    _inherit = 'account.move'

    def unlink(self):
        self.env['vuma.storage.rule'].sudo()._vuma_guard_records(self, 'delete')
        return super().unlink()


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def unlink(self):
        self.env['vuma.storage.rule'].sudo()._vuma_guard_records(self, 'delete')
        return super().unlink()


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def unlink(self):
        self.env['vuma.storage.rule'].sudo()._vuma_guard_records(self, 'delete')
        return super().unlink()


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def unlink(self):
        self.env['vuma.storage.rule'].sudo()._vuma_guard_records(self, 'delete')
        return super().unlink()


class VumaPrivacyRequest(models.Model):
    _inherit = 'vuma.privacy.request'

    def action_anonymise(self):
        for request in self:
            if request.partner_id:
                self.env['vuma.storage.rule'].sudo()._vuma_guard_records(
                    request.partner_id, 'anonymise')
        return super().action_anonymise()
