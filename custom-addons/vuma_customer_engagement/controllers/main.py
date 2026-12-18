# -*- coding: utf-8 -*-
"""Public signing, statement download, WhatsApp webhook and field APIs."""
import base64
import hmac
import json
import logging
from datetime import datetime

from odoo import _, fields
from odoo.exceptions import UserError, ValidationError
from odoo.http import request, route

_logger = logging.getLogger(__name__)


class VumaEngagementController:

    def _json(self, payload, status=200):
        return request.make_response(
            json.dumps(payload), status=status,
            headers=[('Content-Type', 'application/json')])

    def _partner_token_ok(self, partner, token):
        stored = partner.sudo().vuma_portal_token
        return bool(stored and token and hmac.compare_digest(stored, token))

    # ------------------------------------------------------ digital forms
    @route('/vuma/forms/<int:form_id>/sign', type='http', auth='public',
           methods=['GET', 'POST'], csrf=True, website=False)
    def portal_form_sign(self, form_id, access_token=None, **post):
        Form = request.env['vuma.customer.form'].sudo()
        form = Form.browse(form_id).exists()
        if not form or not hmac.compare_digest(form.access_token or '', access_token or ''):
            return request.not_found()
        error = None
        if request.httprequest.method == 'POST':
            try:
                if form.state not in ('draft', 'awaiting_signature'):
                    raise UserError(_('This form is not open for signature.'))
                data = form._get_data()
                for spec in form.template_id._fields_spec():
                    name = spec.get('name')
                    if not name:
                        continue
                    if spec.get('type') == 'checkbox':
                        data[name] = name in post
                    elif name in post:
                        data[name] = post.get(name)
                form.write({'data_json': json.dumps(data)})
                signature = post.get('signature')
                if signature and signature.startswith('data:image'):
                    signature = signature.split(',', 1)[1]
                form.action_sign(
                    post.get('name'), signature or False,
                    email=post.get('email'),
                    ip=request.httprequest.remote_addr)
                return request.redirect(
                    '/vuma/forms/%s/signed?access_token=%s' % (form.id, access_token))
            except (UserError, ValidationError) as exc:
                error = str(exc)
        if form.state not in ('draft', 'awaiting_signature'):
            return request.redirect(
                '/vuma/forms/%s/signed?access_token=%s' % (form.id, access_token))
        return request.render('vuma_customer_engagement.portal_form_sign', {
            'form': form,
            'fields': form.template_id._fields_spec(),
            'data': form._get_data(),
            'access_token': access_token,
            'error': error,
            'csrf_token': request.csrf_token(),
        })

    @route('/vuma/forms/<int:form_id>/signed', type='http', auth='public',
           website=False)
    def portal_form_signed(self, form_id, access_token=None, **kwargs):
        Form = request.env['vuma.customer.form'].sudo()
        form = Form.browse(form_id).exists()
        if not form or not hmac.compare_digest(form.access_token or '', access_token or ''):
            return request.not_found()
        return request.render('vuma_customer_engagement.portal_form_signed', {
            'form': form,
            'access_token': access_token,
        })

    @route('/vuma/forms/<int:form_id>/pdf', type='http', auth='public',
           website=False)
    def portal_form_pdf(self, form_id, access_token=None, **kwargs):
        Form = request.env['vuma.customer.form'].sudo()
        form = Form.browse(form_id).exists()
        if not form or not hmac.compare_digest(form.access_token or '', access_token or ''):
            return request.not_found()
        if form.state != 'signed' or not form.signed_attachment_id:
            return request.not_found()
        pdf = bytes(form.signed_attachment_id.raw)
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(pdf)),
            ('Content-Disposition', 'inline; filename="%s.pdf"' % form.name.replace('/', '-')),
        ])

    # ----------------------------------------------- statement PDF download
    @route('/vuma/statements/<int:partner_id>', type='http', auth='public',
           website=False)
    def portal_statement(self, partner_id, access_token=None, **kwargs):
        partner = request.env['res.partner'].sudo().browse(partner_id).exists()
        if not partner or not self._partner_token_ok(partner, access_token):
            return request.not_found()
        attachment = request.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'res.partner'),
            ('res_id', '=', partner.id),
            ('mimetype', '=', 'application/pdf'),
            ('name', '=like', 'Statement - %'),
        ], order='id desc', limit=1)
        if not attachment:
            return request.not_found()
        pdf = bytes(attachment.raw)
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(pdf)),
            ('Content-Disposition', 'inline; filename="statement.pdf"'),
        ])

    # ------------------------------------------------------ WhatsApp webhook
    @route('/vuma/whatsapp/webhook', type='http', auth='public',
           methods=['GET', 'POST'], csrf=False, website=False)
    def whatsapp_webhook(self, **kwargs):
        if request.httprequest.method == 'GET':
            params = request.env['ir.config_parameter'].sudo()
            expected = params.get_str('vuma_engagement.whatsapp_verify_token', '')
            if expected and kwargs.get('hub.verify_token') == expected:
                return request.make_response(
                    kwargs.get('hub.challenge', ''), headers=[('Content-Type', 'text/plain')])
            return request.make_response('forbidden', status=403)
        raw = request.httprequest.get_data()
        try:
            payload = json.loads(raw.decode() or '{}')
            request.env['vuma.comm.dispatch'].sudo()._process_webhook(
                payload, signature=request.httprequest.headers.get('X-Hub-Signature-256'),
                raw_body=raw)
        except UserError as exc:
            return request.make_response(str(exc), status=403)
        except Exception:
            _logger.exception('WhatsApp webhook processing failed')
            return request.make_response('bad request', status=400)
        return request.make_response('ok', headers=[('Content-Type', 'text/plain')])

    # ------------------------------------------------- field damage API
    @route('/vuma/field/damage', type='http', auth='user', methods=['POST'],
           csrf=False, website=False)
    def field_damage_report(self, **kwargs):
        """JSON endpoint for the field PWA: photos are mandatory.

        Payload: {partner_id, picking_id?, invoice_id?, reporter_type, reason,
        notes?, lines: [{product_id, quantity, description?}],
        photos: [{image: base64, caption?}]}
        """
        try:
            payload = json.loads(request.httprequest.get_data().decode() or '{}')
        except ValueError:
            return self._json({'ok': False, 'error': 'Invalid JSON'}, 400)
        partner = request.env['res.partner'].browse(int(payload.get('partner_id') or 0)).exists()
        if not partner:
            return self._json({'ok': False, 'error': 'Customer is required.'}, 400)
        if not payload.get('photos'):
            return self._json({'ok': False, 'error': 'At least one damage photo is required.'}, 400)
        if not payload.get('lines'):
            return self._json({'ok': False, 'error': 'At least one damaged item is required.'}, 400)
        try:
            report = request.env['vuma.damage.report'].create({
                'partner_id': partner.id,
                'picking_id': int(payload['picking_id']) if payload.get('picking_id') else False,
                'invoice_id': int(payload['invoice_id']) if payload.get('invoice_id') else False,
                'reporter_type': payload.get('reporter_type') or 'rep',
                'reason': payload.get('reason') or 'other',
                'notes': payload.get('notes'),
                'line_ids': [(0, 0, {
                    'product_id': int(line['product_id']),
                    'quantity': float(line.get('quantity') or 1),
                    'description': line.get('description'),
                }) for line in payload['lines']],
            })
            for photo in payload['photos']:
                report.add_photo(photo.get('image'), caption=photo.get('caption'),
                                 latitude=float(photo.get('latitude') or 0),
                                 longitude=float(photo.get('longitude') or 0))
            report.action_submit()
        except (UserError, ValidationError, KeyError, ValueError) as exc:
            return self._json({'ok': False, 'error': str(exc)}, 400)
        return self._json({'ok': True, 'id': report.id, 'name': report.name, 'state': report.state})

    # -------------------------------------------- supplier booking portal
    @route('/vuma/supplier/<int:supplier_id>/book', type='http', auth='public',
           methods=['GET', 'POST'], website=False)
    def supplier_booking(self, supplier_id, access_token=None, **post):
        Supplier = request.env['res.partner'].sudo()
        supplier = Supplier.browse(supplier_id).exists()
        if not supplier or not self._partner_token_ok(supplier, access_token):
            return request.not_found()
        error = None
        success = False
        if request.httprequest.method == 'POST':
            try:
                start = datetime.fromisoformat(post.get('start'))
                stop = datetime.fromisoformat(post.get('stop'))
                rep = request.env['res.users'].sudo().browse(
                    int(post.get('rep_id') or request.env.ref('base.user_admin').id))
                request.env['calendar.event'].sudo().vuma_create_booking(
                    'supplier_booking', supplier.id, rep.id, start, stop,
                    purpose=post.get('purpose') or 'Supplier appointment',
                    supplier_id=supplier.id, notes=post.get('notes'))
                success = True
            except (UserError, ValidationError, ValueError) as exc:
                error = str(exc) or _('Enter a valid start and end time.')
        reps = request.env['res.users'].sudo().search([('share', '=', False), ('active', '=', True)])
        return request.render('vuma_customer_engagement.portal_supplier_booking', {
            'supplier': supplier,
            'access_token': access_token,
            'reps': reps,
            'error': error,
            'success': success,
            'csrf_token': request.csrf_token(),
        })
