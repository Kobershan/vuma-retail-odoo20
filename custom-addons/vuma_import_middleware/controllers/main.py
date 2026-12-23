# -*- coding: utf-8 -*-
"""HTTP endpoints for the /vuma/import page and its JSON API."""
import json
import logging

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)

# Who may open the tool.  The page redirects everyone else back to /vuma and
# the JSON endpoints answer 403.
PAGE_GROUPS = (
    'vuma_retail_ops.group_vuma_ops_manager',
    'vuma_retail_ops.group_vuma_owner',
    'vuma_retail_ops.group_vuma_finance_manager',
    'vuma_retail_ops.group_vuma_debtors',
    'base.group_system',
)


def _allowed():
    return any(request.env.user.has_group(group) for group in PAGE_GROUPS)


def _json_body():
    """POST payload: JSON body when sent as JSON, form params otherwise."""
    content_type = request.httprequest.content_type or ''
    if 'application/json' in content_type:
        try:
            return json.loads(request.httprequest.data or b'{}')
        except ValueError:
            return {}
    return request.params


def _int(value):
    """Best-effort int from a JSON/form value; never raises."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _ok(payload):
    return request.make_json_response(payload)


def _fail(message, status=400):
    return request.make_json_response({'error': str(message)}, status=status)


def _denied():
    return _fail('You do not have access to the import tool.', 403)


def _allowed_companies():
    """Companies the logged-in user may upload into."""
    companies = request.env.user.company_ids.filtered(lambda c: c.active)
    if not companies:
        companies = request.env.company
    return companies.sorted(lambda c: c.id)


def _resolve_company(value):
    """Validate the chosen upload company against the user's allowed companies."""
    if value in (None, '', False):
        return None
    company = request.env['res.company'].sudo().browse(_int(value)).exists()
    if not company or company not in _allowed_companies():
        raise UserError(
            'You cannot upload to that company. Choose one of your allowed companies.')
    return company


class VumaImportController(http.Controller):

    # ------------------------------------------------------------------ #
    # Page
    # ------------------------------------------------------------------ #

    @http.route('/vuma/import', type='http', auth='user', website=True,
                sitemap=False)
    def page(self, **kw):
        if not _allowed():
            return request.redirect('/vuma')
        return request.render('vuma_import_middleware.import_page', {
            'title': 'Data Import',
            'user': request.env.user,
            'company': request.env.company,
            'companies': _allowed_companies(),
        })

    # ------------------------------------------------------------------ #
    # File + mapping
    # ------------------------------------------------------------------ #

    @http.route('/vuma/import/upload', type='http', auth='user',
                methods=['POST'], csrf=False)
    def upload(self):
        if not _allowed():
            return _denied()
        attachment = request.httprequest.files.get('file')
        if not attachment:
            return _fail('No file was received.')
        blob = attachment.read()
        if not blob:
            return _fail('The chosen file is empty.')
        try:
            company = _resolve_company(
                request.httprequest.form.get('company_id')
                or request.params.get('company_id'))
            _record, payload = request.env['vuma.import.file'].\
                create_from_upload(attachment.filename or '', blob, company=company)
        except UserError as error:
            return _fail(error)
        except Exception:  # noqa: BLE001 - never leak a traceback to the UI
            _logger.exception('Import upload failed')
            return _fail('The file could not be read.', 500)
        return _ok(payload)

    @http.route('/vuma/import/schema', type='http', auth='user',
                methods=['GET'], csrf=False)
    def schema(self, **kw):
        if not _allowed():
            return _denied()
        schema_type = request.params.get('schema_type') or 'product'
        if schema_type not in ('product', 'debtor', 'creditor'):
            return _fail('Unknown data set.', 400)
        return _ok(request.env['vuma.import.file']._schema_payload(schema_type))

    @http.route('/vuma/import/automap', type='http', auth='user',
                methods=['POST'], csrf=False)
    def automap(self):
        if not _allowed():
            return _denied()
        body = _json_body()
        try:
            payload = request.env['vuma.import.file'].action_automap(
                _int(body.get('fileId')),
                body.get('schemaType') or '',
                _int(body.get('profileId')) or None)
        except UserError as error:
            return _fail(error)
        except (TypeError, ValueError):
            return _fail('Bad request.')
        return _ok(payload)

    @http.route('/vuma/import/preview', type='http', auth='user',
                methods=['POST'], csrf=False)
    def preview(self):
        if not _allowed():
            return _denied()
        body = _json_body()
        record = request.env['vuma.import.file'].browse(
            _int(body.get('fileId'))).exists()
        if not record:
            return _fail('Unknown import file, please upload again.', 404)
        try:
            return _ok(record.action_preview(body.get('columnMappings') or {}))
        except UserError as error:
            return _fail(error)

    @http.route('/vuma/import/commit', type='http', auth='user',
                methods=['POST'], csrf=False)
    def commit(self):
        if not _allowed():
            return _denied()
        body = _json_body()
        record = request.env['vuma.import.file'].browse(
            _int(body.get('fileId'))).exists()
        if not record:
            return _fail('Unknown import file, please upload again.', 404)
        try:
            company = _resolve_company(
                body.get('companyId') or body.get('company_id')) \
                or record.company_id or request.env.company
            stats = record.action_commit(
                body.get('columnMappings') or {}, company)
        except UserError as error:
            return _fail(error)
        except Exception:  # noqa: BLE001 - reported, never leaked
            _logger.exception('Import commit failed for %s', record.name)
            return _fail('The import failed unexpectedly, see the server log '
                         'for details.', 500)
        return _ok(stats)

    # ------------------------------------------------------------------ #
    # Mapping profiles
    # ------------------------------------------------------------------ #

    @http.route('/vuma/import/profiles', type='http', auth='user',
                methods=['GET'], csrf=False)
    def profiles(self, **kw):
        if not _allowed():
            return _denied()
        schema_type = request.params.get('schema_type') or 'product'
        if schema_type not in ('product', 'debtor', 'creditor'):
            return _fail('Unknown data set.', 400)
        records = request.env['vuma.import.profile'].search(
            [('schema_type', '=', schema_type)], order='name')
        return _ok({'profiles': [{
            'id': profile.id,
            'name': profile.name,
            'sourceSystem': profile.source_system or '',
            'useCount': profile.use_count,
        } for profile in records]})

    @http.route('/vuma/import/profiles/save', type='http', auth='user',
                methods=['POST'], csrf=False)
    def profile_save(self):
        if not _allowed():
            return _denied()
        body = _json_body()
        name = (body.get('name') or '').strip()
        if not name:
            return _fail('Give the mapping a name.')
        record = request.env['vuma.import.file'].browse(
            _int(body.get('fileId'))).exists()
        if not record:
            return _fail('Unknown import file, please upload again.', 404)
        schema_type = body.get('schemaType') or record.schema_type
        if schema_type not in ('product', 'debtor', 'creditor'):
            return _fail('Unknown data set.')
        try:
            mapping = record._clean_mapping(
                body.get('columnMappings') or {}, require_complete=True)
        except UserError as error:
            return _fail(error)
        profile = request.env['vuma.import.profile'].upsert_from(
            name, schema_type, body.get('sourceSystem'),
            record._headers(), mapping)
        record.write({'schema_type': schema_type,
                      'matched_profile_id': profile.id})
        return _ok({'profile': {
            'id': profile.id,
            'name': profile.name,
            'sourceSystem': profile.source_system or '',
        }})

    @http.route('/vuma/import/profiles/delete', type='http', auth='user',
                methods=['POST'], csrf=False)
    def profile_delete(self):
        if not _allowed():
            return _denied()
        body = _json_body()
        profile = request.env['vuma.import.profile'].browse(
            _int(body.get('id'))).exists()
        if not profile:
            return _fail('Mapping not found.', 404)
        profile.unlink()
        return _ok({'deleted': True})
