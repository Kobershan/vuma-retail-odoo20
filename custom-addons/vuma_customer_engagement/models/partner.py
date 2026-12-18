# -*- coding: utf-8 -*-
"""Customer contact channels, document recipients and statement delivery."""
import re
import secrets

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Countries that commonly occur in the Vuma book.  This is only a fallback for
# partners without a country; a number saved in international form always wins.
_DIAL_CODES = {
    'ZA': '27', 'NA': '264', 'BW': '267', 'ZW': '263', 'ZM': '260',
    'MZ': '258', 'LS': '266', 'SZ': '268', 'AO': '244', 'MW': '265',
    'GB': '44', 'US': '1', 'CA': '1', 'AU': '61', 'IN': '91',
}


class ResPartnerEngagement(models.Model):
    _inherit = 'res.partner'

    vuma_doc_contact = fields.Boolean(
        string='Receives Customer Documents', default=True,
        help='When set, this contact is copied on invoices, credit notes, '
             'statements and proof of delivery. Clear it for contacts who '
             'must not receive financial information.')
    vuma_account_rep_id = fields.Many2one(
        'res.users', string='Account Representative', tracking=True,
        help='Included in customer document emails and responsible for visits.')
    vuma_auto_send_documents = fields.Boolean(
        string='Auto-send Invoices, Credit Notes and PODs', default=True)

    vuma_whatsapp_number = fields.Char(
        string='WhatsApp Number', help='Captured number before normalisation.')
    vuma_whatsapp_e164 = fields.Char(
        string='WhatsApp (E.164)', readonly=True, copy=False, index=True)
    vuma_whatsapp_state = fields.Selection(
        [('unverified', 'Unverified'), ('pending', 'Verification Sent'),
         ('verified', 'Verified'), ('invalid', 'Invalid Number'),
         ('opted_out', 'Opted Out')],
        string='WhatsApp Status', default='unverified', readonly=True,
        copy=False, tracking=True)
    vuma_whatsapp_verified_at = fields.Datetime(
        string='WhatsApp Verified On', readonly=True, copy=False)
    vuma_whatsapp_verification_code = fields.Char(
        string='WhatsApp Verification Code', readonly=True, copy=False,
        groups='base.group_system')
    vuma_whatsapp_verification_expiry = fields.Datetime(
        string='WhatsApp Code Expiry', readonly=True, copy=False,
        groups='base.group_system')
    vuma_whatsapp_opt_in_source = fields.Char(
        string='WhatsApp Opt-in Source', copy=False)
    vuma_portal_token = fields.Char(
        string='Portal Link Token', copy=False, readonly=True,
        default=lambda self: secrets.token_urlsafe(24))

    vuma_statement_status = fields.Selection(
        [('not_sent', 'Not Sent'), ('sent', 'Sent'), ('partial', 'Part Sent'),
         ('failed', 'Failed')],
        string='Statement Delivery', default='not_sent', readonly=True,
        copy=False)
    vuma_statement_last_sent_on = fields.Datetime(
        string='Statement Last Sent On', readonly=True, copy=False)

    vuma_visit_count_90d = fields.Integer(
        string='Visits (90 days)', compute='_compute_vuma_visit_metrics')
    vuma_last_visit_on = fields.Datetime(
        string='Last Visit', compute='_compute_vuma_visit_metrics')
    vuma_avg_visit_interval_days = fields.Float(
        string='Average Days Between Visits',
        compute='_compute_vuma_visit_metrics')

    @api.model
    def _vuma_normalize_phone(self, number, country=None):
        """Return an E.164-like number (``+<digits>``) or ``False``.

        This normalises formatting, it does not prove the number exists on
        WhatsApp.  Verification is deliberately a separate confirmed step.
        """
        number = (number or '').strip()
        if not number:
            return False
        raw = re.sub(r'[^\d+]', '', number)
        if raw.startswith('+'):
            digits = re.sub(r'\D', '', raw)
            return '+%s' % digits if 8 <= len(digits) <= 15 else False
        digits = re.sub(r'\D', '', raw)
        if not digits:
            return False
        if digits.startswith('00'):
            digits = digits[2:]
            return '+%s' % digits if 8 <= len(digits) <= 15 else False
        country = country or self.env.company.country_id
        code = _DIAL_CODES.get(country.code) if country else None
        if not code and country and getattr(country, 'phone_code', False):
            code = str(country.phone_code).lstrip('+')
        if not code:
            return False
        if digits.startswith(code):
            candidate = digits
        else:
            candidate = code + digits.lstrip('0')
        return '+%s' % candidate if 8 <= len(candidate) <= 15 else False

    @api.onchange('vuma_whatsapp_number', 'country_id')
    def _onchange_vuma_whatsapp_number(self):
        normalized = self._vuma_normalize_phone(
            self.vuma_whatsapp_number, self.country_id)
        self.vuma_whatsapp_e164 = normalized or False
        if normalized != (self.vuma_whatsapp_e164 or False):
            self.vuma_whatsapp_state = 'unverified'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._vuma_sync_whatsapp_number()
        return records

    def write(self, vals):
        old = {p.id: (p.vuma_whatsapp_e164, p.vuma_whatsapp_state) for p in self}
        result = super().write(vals)
        if 'vuma_whatsapp_number' in vals or 'country_id' in vals:
            for partner in self:
                normalized = partner._vuma_normalize_phone(
                    partner.vuma_whatsapp_number, partner.country_id)
                if normalized != old[partner.id][0]:
                    # A different number must be verified again.
                    super(ResPartnerEngagement, partner).write({
                        'vuma_whatsapp_e164': normalized or False,
                        'vuma_whatsapp_state': 'unverified',
                        'vuma_whatsapp_verified_at': False,
                    })
        return result

    def _vuma_sync_whatsapp_number(self):
        for partner in self:
            if partner.vuma_whatsapp_number and not partner.vuma_whatsapp_e164:
                normalized = partner._vuma_normalize_phone(
                    partner.vuma_whatsapp_number, partner.country_id)
                if normalized:
                    partner.sudo().write({'vuma_whatsapp_e164': normalized})

    def action_vuma_send_whatsapp_verification(self):
        """Send a one-time code. The number stays ``pending`` until confirmed."""
        for partner in self:
            number = partner.vuma_whatsapp_e164 or partner._vuma_normalize_phone(
                partner.vuma_whatsapp_number, partner.country_id)
            if not number:
                partner.vuma_whatsapp_state = 'invalid'
                raise UserError(_(
                    '%s has no valid WhatsApp number. Capture it in '
                    'international format, e.g. +27821234567.', partner.name))
            code = '%06d' % (int.from_bytes(
                __import__('secrets').token_bytes(3), 'big') % 1000000)
            partner.sudo().write({
                'vuma_whatsapp_e164': number,
                'vuma_whatsapp_state': 'pending',
                'vuma_whatsapp_verification_code': code,
                'vuma_whatsapp_verification_expiry': fields.Datetime.add(
                    fields.Datetime.now(), minutes=15),
            })
            provider = self.env['vuma.comm.dispatch']
            sent = provider._send_whatsapp_verification(partner, code)
            if not sent:
                partner.sudo().write({'vuma_whatsapp_state': 'unverified'})
                raise UserError(_(
                    'The WhatsApp verification message could not be sent. '
                    'Check the WhatsApp provider configuration.'))
            partner.message_post(body=_(
                'WhatsApp verification code sent to %s. Confirm the code '
                'once the customer receives it.', number))
        return True

    def action_vuma_confirm_whatsapp(self, code=None):
        """Confirm ownership of the number with the one-time code."""
        for partner in self:
            code = code if code is not None else partner.vuma_whatsapp_verification_code
            expected = partner.sudo().vuma_whatsapp_verification_code
            expiry = partner.sudo().vuma_whatsapp_verification_expiry
            if not expected or not expiry or expiry < fields.Datetime.now():
                raise UserError(_('The WhatsApp verification code has expired. Send a new one.'))
            if str(code or '').strip() != expected:
                raise UserError(_('The WhatsApp verification code is incorrect.'))
            partner.sudo().write({
                'vuma_whatsapp_state': 'verified',
                'vuma_whatsapp_verified_at': fields.Datetime.now(),
                'vuma_whatsapp_verification_code': False,
                'vuma_whatsapp_verification_expiry': False,
                'vuma_whatsapp_opt_in_source': 'one-time code',
            })
            partner.message_post(body=_('WhatsApp number verified.'))
        return True

    def _vuma_document_recipients(self):
        """Primary address, document contacts and account representative.

        Contacts under the customer account are copied in; contacts explicitly
        marked as not receiving documents are skipped.
        """
        self.ensure_one()
        account = self.parent_id if self.parent_id and self.parent_id.customer_rank else self
        contacts = self.env['res.partner']
        seen = set()

        def add(partner, primary=False):
            email = (partner.email or '').strip()
            if not email:
                return None
            key = email.lower()
            if key in seen:
                return None
            seen.add(key)
            return email

        primary = add(account) if account.vuma_doc_contact else None
        cc = []
        candidates = account | account.child_ids.filtered(
            lambda c: c.type == 'contact' and c.vuma_doc_contact)
        for contact in candidates:
            if contact == account and not primary:
                continue
            email = add(contact)
            if email and contact != account:
                cc.append(email)
        rep = account.vuma_account_rep_id
        if rep and rep.email:
            email = add(rep)
            if email:
                cc.append(email)
        return {
            'email_to': primary,
            'email_cc': cc,
            'partner': account,
            'rep': rep,
        }

    def _vuma_email_envelope(self):
        """Return ``(to, cc)`` with a populated To address whenever any
        customer contact or the representative has an address."""
        self.ensure_one()
        recipients = self._vuma_document_recipients()
        if recipients['email_to']:
            return recipients['email_to'], list(recipients['email_cc'])
        cc = list(recipients['email_cc'])
        return (cc[0], cc[1:]) if cc else (False, [])

    def _compute_vuma_visit_metrics(self):
        completed = self.env['calendar.event'].search([
            ('vuma_appointment_type', '!=', False),
            ('vuma_customer_id', 'in', self.ids),
            ('vuma_visit_state', '=', 'completed'),
        ])
        now = fields.Datetime.now()
        for partner in self:
            visits = completed.filtered(lambda e: e.vuma_customer_id == partner)
            partner.vuma_visit_count_90d = len(visits.filtered(
                lambda e: e.vuma_checkin_at and e.vuma_checkin_at >= fields.Datetime.subtract(now, days=90)))
            partner.vuma_last_visit_on = max(
                visits.mapped('vuma_checkin_at')) if visits else False
            starts = sorted(v.vuma_checkin_at for v in visits if v.vuma_checkin_at)
            gaps = [(b - a).total_seconds() / 86400.0 for a, b in zip(starts, starts[1:])]
            partner.vuma_avg_visit_interval_days = sum(gaps) / len(gaps) if gaps else 0.0

    # ------------------------------------------------------------ statements
    def _vuma_send_statement(self, date_from, date_to, force=False):
        """Replace the email-only statement sender with a logged, two-channel
        dispatch. Existing callers and cron jobs keep the same contract: they
        receive True when at least one channel accepted the statement.
        """
        self.ensure_one()
        if not force and not self._vuma_has_statement_balance(date_to):
            return False
        email_to, email_cc = self._vuma_email_envelope()
        can_email = bool(email_to)
        can_wa = (self.vuma_whatsapp_state == 'verified'
                  and bool(self.vuma_whatsapp_e164))
        if not can_email and not can_wa:
            self.env['vuma.notification'].notify(
                self,
                ['vuma_retail_ops.group_vuma_debtors',
                 'vuma_retail_ops.group_vuma_finance_manager'],
                _('Statement ready for customer without a delivery channel'),
                _('%(partner)s has no email address or verified WhatsApp '
                  'number. Statement to %(date)s cannot be sent.',
                  partner=self.name, date=date_to),
            )
            return False
        attachment = self._vuma_render_statement(date_from, date_to)
        dispatch_model = self.env['vuma.comm.dispatch']
        dispatches = dispatch_model
        if can_email:
            dispatches |= dispatch_model._queue(
                partner=self, document_type='statement', res_model='res.partner',
                res_id=self.id, revision=str(date_to), channel='email',
                recipient=email_to,
                attachment=attachment,
                subject='Vuma statement — %s' % date_to,
                body='<p>Dear %s,</p><p>Attached is your consolidated statement '
                     'to %s.</p><p>Kind regards,<br/>Vuma Retail</p>' % (self.name, date_to),
                extra_cc=email_cc)
        if can_wa:
            dispatches |= dispatch_model._queue(
                partner=self, document_type='statement', res_model='res.partner',
                res_id=self.id, revision=str(date_to), channel='whatsapp',
                recipient=self.vuma_whatsapp_e164, attachment=attachment,
                subject='Vuma statement — %s' % date_to,
                body='Your Vuma statement to %s is ready. Open it securely: %s'
                     % (date_to, self._vuma_statement_link()))
        dispatches.action_send()
        sent = dispatches.filtered(lambda d: d.status in ('sent', 'delivered', 'read'))
        if sent:
            self.sudo().write({
                'vuma_statement_last_sent': fields.Date.context_today(self),
                'vuma_statement_status': 'sent' if len(sent) == len(dispatches) else 'partial',
                'vuma_statement_last_sent_on': fields.Datetime.now(),
            })
        else:
            self.sudo().write({'vuma_statement_status': 'failed'})
        self.message_post(body=_(
            'Statement %(from)s to %(to)s dispatched: %(sent)s of %(total)s channels accepted.',
            **{'from': date_from, 'to': date_to, 'sent': len(sent),
               'total': len(dispatches)}))
        return bool(sent)

    def _vuma_ensure_portal_token(self):
        self.ensure_one()
        if not self.sudo().vuma_portal_token:
            self.sudo().write({'vuma_portal_token': secrets.token_urlsafe(24)})
        return self.sudo().vuma_portal_token

    def _vuma_statement_link(self):
        self.ensure_one()
        token = self._vuma_ensure_portal_token()
        base = self.env['ir.config_parameter'].sudo().get_str('web.base.url')
        return '%s/vuma/statements/%s?access_token=%s' % (base, self.id, token)

    def action_vuma_supplier_booking_link(self):
        self.ensure_one()
        token = self._vuma_ensure_portal_token()
        base = self.env['ir.config_parameter'].sudo().get_str('web.base.url')
        return {
            'type': 'ir.actions.act_url',
            'target': 'new',
            'url': '%s/vuma/supplier/%s/book?access_token=%s' % (base, self.id, token),
        }

    def action_vuma_send_statement(self):
        today = fields.Date.context_today(self)
        date_from, date_to = self._vuma_statement_period(today)
        sent = 0
        for partner in self:
            if partner._vuma_send_statement(date_from, date_to, force=True):
                sent += 1
        if not sent:
            raise UserError(_(
                'The statement could not be sent. Check that the customer has '
                'an email address or a verified WhatsApp number.'))
        return True
