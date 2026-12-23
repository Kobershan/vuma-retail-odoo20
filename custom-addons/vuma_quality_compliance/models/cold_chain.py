# -*- coding: utf-8 -*-
"""Cold-chain devices and temperature logs."""
from odoo import _, api, fields, models


class VumaColdChainDevice(models.Model):
    _name = 'vuma.cold.chain.device'
    _description = 'Cold Chain Device'
    _order = 'name'

    name = fields.Char(string='Device', required=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    location_id = fields.Many2one('stock.location', string='Stock Location')
    vehicle = fields.Char(string='Vehicle')
    min_temp = fields.Float(string='Min Temperature (°C)', required=True)
    max_temp = fields.Float(string='Max Temperature (°C)', required=True)
    active = fields.Boolean(default=True)
    log_ids = fields.One2many(
        'vuma.temperature.log', 'device_id', string='Temperature Logs')
    notes = fields.Text(string='Notes')


class VumaTemperatureLog(models.Model):
    _name = 'vuma.temperature.log'
    _description = 'Cold Chain Temperature Log'
    _inherit = ['mail.thread']
    _order = 'reading_time desc, id desc'

    device_id = fields.Many2one(
        'vuma.cold.chain.device', string='Device', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='device_id.company_id', store=True, readonly=True)
    reading_time = fields.Datetime(
        string='Reading Time', required=True, default=fields.Datetime.now)
    temperature = fields.Float(string='Temperature (°C)', required=True)
    recorded_by_id = fields.Many2one(
        'res.users', string='Recorded By', default=lambda self: self.env.user)
    source = fields.Selection(
        [('manual', 'Manual Check'), ('sensor', 'Sensor / Telemetry')],
        string='Source', default='manual', required=True)
    excursion = fields.Boolean(
        string='Excursion', compute='_compute_excursion', store=True, index=True)
    action_taken = fields.Text(string='Corrective Action')
    state = fields.Selection(
        [('ok', 'OK'), ('excursion', 'Excursion'), ('resolved', 'Resolved')],
        string='Status', default='ok', required=True)
    ncr_id = fields.Many2one('vuma.ncr', string='NCR')

    @api.depends('temperature', 'device_id.min_temp', 'device_id.max_temp')
    def _compute_excursion(self):
        for log in self:
            device = log.device_id
            log.excursion = bool(
                device and (log.temperature < device.min_temp
                            or log.temperature > device.max_temp))

    @api.model_create_multi
    def create(self, vals_list):
        logs = super().create(vals_list)
        logs.filtered('excursion').write({'state': 'excursion'})
        return logs

    def action_resolve(self):
        self.write({'state': 'resolved'})
        return True

    def action_create_ncr(self):
        for log in self:
            if log.ncr_id:
                continue
            ncr = self.env['vuma.ncr'].create({
                'name': _('Cold chain excursion %s', log.device_id.name),
                'company_id': log.company_id.id,
                'source': 'cold_chain',
                'severity': 'critical' if log.temperature < log.device_id.min_temp - 5
                or log.temperature > log.device_id.max_temp + 5 else 'major',
                'description': _(
                    'Temperature %(temp).1f°C outside range %(min).1f to %(max).1f°C '
                    'on %(device)s at %(time)s.',
                    temp=log.temperature, min=log.device_id.min_temp,
                    max=log.device_id.max_temp, device=log.device_id.name,
                    time=log.reading_time),
                'owner_id': self.env.user.id,
            })
            log.ncr_id = ncr.id
        return True
