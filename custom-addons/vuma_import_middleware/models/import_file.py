# -*- coding: utf-8 -*-
"""Uploaded spreadsheet: parse once, preview live, commit in chunks.

The record keeps the raw file (as an attachment), the detected header row
and column names, so preview and commit re-read the same file deterministically
— column names are mapped by index, never re-guessed.
"""
import json
import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes
from odoo.tools.float_utils import float_compare

from ..utils import spreadsheet, transform

_logger = logging.getLogger(__name__)

CHUNK_SIZE = 500
MAX_REPORTED = 50


class VumaImportFile(models.Model):
    _name = 'vuma.import.file'
    _description = 'Uploaded spreadsheet'
    _order = 'create_date desc'

    name = fields.Char(required=True)
    data = fields.Binary(attachment=True, required=True)
    schema_type = fields.Selection(
        [('product', 'Products'), ('debtor', 'Debtors')],
        required=True, default='product')
    header_row = fields.Integer(default=1)
    headers_json = fields.Text(string='Columns')
    row_count = fields.Integer(default=0)
    state = fields.Selection(
        [('parsed', 'Parsed'), ('committed', 'Committed')],
        default='parsed')
    matched_profile_id = fields.Many2one(
        'vuma.import.profile', string='Mapping profile', ondelete='set null')
    result_json = fields.Text()
    user_id = fields.Many2one(
        'res.users', string='Uploaded by', default=lambda self: self.env.uid,
        readonly=True)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def _headers(self):
        self.ensure_one()
        try:
            data = json.loads(self.headers_json or '[]')
        except ValueError:
            return []
        return data if isinstance(data, list) else []

    def _raw_data(self):
        self.ensure_one()
        if not self.data:
            raise UserError(
                _('The uploaded file is no longer available, please upload '
                  'it again.'))
        return bytes(self.data)

    @api.model
    def _field_exists(self, schema_type, field_name):
        model = 'product.template' if schema_type == 'product' else 'res.partner'
        return field_name in self.env[model]._fields

    @api.model
    def _target_keys(self, schema_type):
        """Target keys on offer for *schema_type*, honouring field guards."""
        keys = []
        for target in transform.SCHEMAS.get(schema_type, []):
            guard = target.get('guard')
            if guard and not self._field_exists(schema_type, guard):
                continue
            keys.append(target['key'])
        return keys

    @api.model
    def _schema_payload(self, schema_type):
        """Dropdown definition for the mapper UI."""
        targets = []
        model = 'product.template' if schema_type == 'product' else 'res.partner'
        for target in transform.SCHEMAS.get(schema_type, []):
            guard = target.get('guard')
            if guard and guard not in self.env[model]._fields:
                continue
            targets.append({
                'key': target['key'],
                'label': target['label'],
                'type': target['type'],
                'group': target['group'],
                'required': bool(target.get('required')),
                'keyField': bool(target.get('key_field')),
                'help': target.get('help') or '',
            })
        groups = []
        for target in targets:
            if target['group'] not in groups:
                groups.append(target['group'])
        return {'schemaType': schema_type, 'targets': targets,
                'groups': groups}

    # ------------------------------------------------------------------ #
    # Upload / auto-map / preview
    # ------------------------------------------------------------------ #

    @api.model
    def create_from_upload(self, filename, blob):
        if len(blob) > spreadsheet.MAX_FILE_BYTES:
            raise UserError(
                _('The file is larger than %d MB — please split it first.')
                % (spreadsheet.MAX_FILE_BYTES // (1024 * 1024)))
        try:
            info = spreadsheet.parse_file(blob, filename)
        except ValueError as error:
            raise UserError(str(error)) from error
        headers = info['headers']
        schema_type = transform.detect_schema(headers)

        # keep the filestore tidy: only the latest draft per user survives
        stale = self.search([('state', '=', 'parsed'),
                             ('user_id', '=', self.env.uid)])
        if stale:
            stale.unlink()

        profile = self._match_profile(headers, schema_type)
        mapping, confidences = transform.auto_map(
            headers, schema_type,
            profile=profile.as_profile_dict() if profile else None,
            target_keys=self._target_keys(schema_type))
        record = self.create({
            'name': filename,
            'data': BinaryBytes(blob, filename=filename),
            'schema_type': schema_type,
            'header_row': info['header_row'],
            'headers_json': json.dumps(headers),
            'row_count': info['row_count'],
            'matched_profile_id': profile.id if profile else False,
        })
        payload = record._payload(mapping, confidences, profile)
        payload.update({
            'fileId': record.id,
            'fileName': record.name,
            'headerRow': record.header_row,
            'rowCount': record.row_count,
            'samples': info['samples'],
        })
        return record, payload

    @api.model
    def _match_profile(self, headers, schema_type):
        profiles = self.env['vuma.import.profile'].search(
            [('schema_type', '=', schema_type)])
        if not profiles:
            return None
        best = transform.match_profile(
            headers, [profile.as_profile_dict() for profile in profiles])
        if not best:
            return None
        return self.env['vuma.import.profile'].browse(best['id']).exists()

    @api.model
    def action_automap(self, file_id, schema_type, profile_id=None):
        record = self.browse(file_id).exists()
        if not record:
            raise UserError(_('Unknown import file, please upload again.'))
        if schema_type not in ('product', 'debtor'):
            raise UserError(_('Unknown data set.'))
        headers = record._headers()
        target_keys = self._target_keys(schema_type)

        profile = None
        if profile_id:
            profile = self.env['vuma.import.profile'].browse(profile_id)
            profile = profile.exists() or None
            if profile and profile.schema_type != schema_type:
                profile = None
        else:
            profile = record._match_profile(headers, schema_type)

        mapping, confidences = transform.auto_map(
            headers, schema_type,
            profile=profile.as_profile_dict() if profile else None,
            target_keys=target_keys)
        record.write({
            'schema_type': schema_type,
            'matched_profile_id': profile.id if profile else False,
        })
        return record._payload(mapping, confidences, profile)

    def _payload(self, mapping, confidences, profile):
        self.ensure_one()
        return {
            'schemaType': self.schema_type,
            'headers': self._headers(),
            'mapping': mapping,
            'confidences': confidences,
            'profile': ({
                'id': profile.id,
                'name': profile.name,
                'sourceSystem': profile.source_system or '',
            } if profile else None),
            'preview': self.action_preview(mapping),
        }

    def _first_rows(self, count):
        self.ensure_one()
        data = self._raw_data()
        headers = self._headers()
        rows = []
        for _row_number, values in spreadsheet.iter_data_rows(
                data, self.name, self.header_row, headers):
            rows.append(values)
            if len(rows) >= count:
                break
        return rows

    def action_preview(self, column_mappings):
        """Transform the first rows under the current mapping (lenient — an
        empty or partial mapping just renders fewer columns)."""
        self.ensure_one()
        mapping = self._clean_mapping(column_mappings, require_complete=False)
        rows = self._first_rows(spreadsheet.PREVIEW_ROWS)
        return transform.build_preview(
            self.schema_type, self._headers(), rows, mapping)

    # ------------------------------------------------------------------ #
    # Mapping validation
    # ------------------------------------------------------------------ #

    def _clean_mapping(self, column_mappings, require_complete=True):
        """Validate a {source: target} mapping against schema + file.

        Unknown columns/targets always raise (they signal a stale UI);
        required-field and upsert-key rules only apply when committing.
        """
        self.ensure_one()
        headers = self._headers()
        schema_type = self.schema_type
        target_keys = set(self._target_keys(schema_type))
        mapping = {}
        for source, target in (column_mappings or {}).items():
            if not target:
                continue
            if source not in headers:
                raise UserError(
                    _('Unknown column "%s" — please re-upload the file.')
                    % source)
            if target not in target_keys:
                raise UserError(_('Unknown target field "%s".') % target)
            mapping[source] = target
        if not require_complete:
            return mapping
        if not mapping:
            raise UserError(
                _('Map at least one column before importing.'))
        mapped = set(mapping.values())
        for target in transform.SCHEMAS[schema_type]:
            if target.get('required') and target['key'] not in mapped:
                raise UserError(
                    _('Map the required field "%s" before importing.')
                    % target['label'])
        if schema_type == 'product' and not mapped & {'barcode', 'sku'}:
            raise UserError(
                _('Map the Barcode or SKU column — it is how existing '
                  'products are matched.'))
        return mapping

    # ------------------------------------------------------------------ #
    # Commit
    # ------------------------------------------------------------------ #

    def action_commit(self, column_mappings, company):
        """Batch upsert every data row; returns created/updated/skipped."""
        self.ensure_one()
        mapping = self._clean_mapping(column_mappings)
        headers = self._headers()
        schema_type = self.schema_type
        data = self._raw_data()

        stats = {'created': 0, 'updated': 0, 'skipped': 0, 'total': 0,
                 'errors': [], 'warnings': []}
        chunk = []
        for row_number, values in spreadsheet.iter_data_rows(
                data, self.name, self.header_row, headers):
            stats['total'] += 1
            chunk.append((row_number, values))
            if len(chunk) >= CHUNK_SIZE:
                self._commit_chunk(chunk, headers, mapping, schema_type,
                                   company, stats)
                chunk = []
        if chunk:
            self._commit_chunk(chunk, headers, mapping, schema_type,
                               company, stats)

        if stats['total'] and not (stats['created'] or stats['updated']
                                   or stats['skipped']):
            _logger.warning(
                'Import of %s produced no rows: errors=%s', self.name,
                stats['errors'][:5])

        result = {
            'created': stats['created'],
            'updated': stats['updated'],
            'skipped': stats['skipped'],
            'total': stats['total'],
            'errors': stats['errors'][:MAX_REPORTED],
            'errorCount': len(stats['errors']),
            'warnings': stats['warnings'][:MAX_REPORTED],
            'warningCount': len(stats['warnings']),
        }
        vals = {'state': 'committed', 'result_json': json.dumps(result)}
        if self.matched_profile_id:
            self.matched_profile_id.write({
                'last_used_at': fields.Datetime.now(),
                'use_count': self.matched_profile_id.use_count + 1,
            })
        self.write(vals)
        return result

    def _commit_chunk(self, chunk, headers, mapping, schema_type, company,
                      stats):
        if schema_type == 'product':
            self._commit_products(chunk, headers, mapping, company, stats)
        else:
            self._commit_debtors(chunk, headers, mapping, company, stats)

    def _prepare_rows(self, chunk, headers, mapping, schema_type):
        """Raw rows -> (row_number, {target: cleaned value}, warnings)."""
        definitions = transform.TARGETS_BY_KEY[schema_type]
        prepared = []
        for row_number, values in chunk:
            row = {}
            warnings = []
            for index, header in enumerate(headers):
                target = mapping.get(header)
                if not target or target in row:
                    continue
                definition = definitions.get(target)
                if not definition:
                    continue
                raw = values[index] if index < len(values) else None
                cleaned = transform.clean_value(definition['type'], raw)
                if cleaned is None and not transform.is_empty(raw):
                    warnings.append(
                        'Row %d: "%s" is not a valid %s for "%s" — left '
                        'unchanged.' % (
                            row_number, str(raw).strip()[:40],
                            transform.TYPE_WORDS.get(definition['type'],
                                                      'value'),
                            definition['label']))
                if cleaned is not None:
                    row[target] = cleaned
            prepared.append((row_number, row, warnings))
        return prepared

    # ------------------------------------------------------------------ #
    # Products
    # ------------------------------------------------------------------ #

    def _commit_products(self, chunk, headers, mapping, company, stats):
        Product = self.env['product.product'].sudo().with_company(company)
        prepared = self._prepare_rows(chunk, headers, mapping, 'product')

        barcodes = {row['barcode'] for _n, row, _w in prepared
                    if row.get('barcode')}
        skus = {row['sku'] for _n, row, _w in prepared if row.get('sku')}
        by_barcode = {}
        by_sku = {}
        if barcodes:
            found = Product.with_context(active_test=False).search(
                [('barcode', 'in', list(barcodes))])
            by_barcode = {p.barcode: p for p in found if p.barcode}
        if skus:
            found = Product.with_context(active_test=False).search(
                [('default_code', 'in', list(skus))])
            by_sku = {p.default_code: p for p in found if p.default_code}

        seen_keys = set()
        for row_number, row, warnings in prepared:
            stats['warnings'].extend(warnings)
            key = row.get('barcode') or row.get('sku')
            if not key:
                stats['skipped'] += 1
                stats['warnings'].append(
                    'Row %d: skipped — no Barcode or SKU value.' % row_number)
                continue
            if key in seen_keys:
                stats['warnings'].append(
                    'Row %d: duplicate key "%s" inside the file — the last '
                    'row wins.' % (row_number, key))
            seen_keys.add(key)
            product = None
            if row.get('barcode'):
                product = by_barcode.get(row['barcode'])
            if product is None and row.get('sku'):
                product = by_sku.get(row['sku'])
            is_new = product is None
            try:
                with self.env.cr.savepoint():
                    vals = self._product_vals(row, company, is_new)
                    if is_new:
                        if not row.get('product_name'):
                            raise UserError(
                                'the row has no Product Name to create with')
                        product = Product.create(vals)
                    elif vals:
                        product.write(vals)
                    if 'active' in vals:
                        # keep template and variant in step so archived
                        # products disappear everywhere
                        product.product_tmpl_id.write(
                            {'active': vals['active']})
                    self._apply_stock(product, row, company, stats)
            except Exception as error:  # noqa: BLE001 - reported per row
                _logger.exception('Import: product row %s failed', row_number)
                stats['errors'].append({
                    'row': row_number,
                    'message': _error_message(error),
                })
                continue
            # a later row with the same key must UPDATE this record, not
            # create a second one
            if product.barcode:
                by_barcode[product.barcode] = product
            if product.default_code:
                by_sku[product.default_code] = product
            stats['created' if is_new else 'updated'] += 1

    def _product_vals(self, row, company, create):
        """Cleaned targets -> product.product write values.

        product.product delegates template fields through _inherits, so the
        guard simply checks the combined field set — that also switches off
        guarded targets (POS unavailable) automatically.
        """
        vals = {}
        product_fields = self.env['product.product']._fields
        direct = {
            'barcode': 'barcode',
            'sku': 'default_code',
            'product_name': 'name',
            'parent_barcode': 'vuma_parent_barcode',
            'selling_price_incl': 'list_price',
            'weight': 'weight',
            'description_sale': 'description_sale',
            'stock_controlled': 'is_storable',
            'till_item': 'available_in_pos',
        }
        for key, field in direct.items():
            if key in row and row[key] is not None and field in product_fields:
                vals[field] = row[key]
        # cost: the landed cost column wins over the average cost column
        if row.get('avg_cost_excl') is not None:
            vals['standard_price'] = row['avg_cost_excl']
        if row.get('cost_price_excl') is not None:
            vals['standard_price'] = row['cost_price_excl']
        if row.get('discontinued') is not None:
            vals['active'] = not row['discontinued']
        # stock on hand implies inventory tracking unless told otherwise
        if (row.get('stock_quantity') is not None
                and row.get('stock_controlled') is None):
            vals['is_storable'] = True

        categ_id, department_id = self._resolve_categories(
            row, create=create)
        if categ_id:
            vals['categ_id'] = categ_id
        if department_id:
            vals['vuma_department_id'] = department_id
        return vals

    def _resolve_categories(self, row, create):
        """Find-or-create the category chain; returns (categ_id, dept_id)."""
        Category = self.env['product.category'].sudo()
        Department = self.env['vuma.department'].sudo()
        parent = None
        categ = None
        root_name = None
        for name in (row.get('category'), row.get('sub_category_1'),
                     row.get('sub_category_2')):
            if not name:
                continue
            if root_name is None:
                root_name = name
            domain = [('name', '=', name),
                      ('parent_id', '=', parent.id if parent else False)]
            categ = Category.search(domain, limit=1)
            if not categ:
                categ = Category.create({
                    'name': name,
                    'parent_id': parent.id if parent else False,
                })
            parent = categ

        department_id = False
        if row.get('department'):
            department = Department.search(
                [('name', '=', row['department'])], limit=1)
            if not department:
                department = Department.create({
                    'name': row['department'], 'active': True})
            department_id = department.id
        elif create and root_name:
            # mirrors Vuma's catalogue convention: the top-level category
            # name is also the stock department (see vuma.department seed)
            department = Department.search(
                [('name', '=', root_name)], limit=1)
            if not department:
                department = Department.create(
                    {'name': root_name, 'active': True})
            department_id = department.id
        return (categ.id if categ else False), department_id

    def _apply_stock(self, product, row, company, stats):
        """Absolute on-hand quantity via an inventory adjustment."""
        quantity = row.get('stock_quantity')
        if quantity is None:
            return
        if row.get('stock_controlled') is False:
            stats['warnings'].append(
                'Row: stock quantity skipped — the product is not stock '
                'controlled.')
            return
        try:
            with self.env.cr.savepoint():
                Quant = self.env['stock.quant'].sudo().with_company(company)
                warehouse = self.env['stock.warehouse'].sudo().search(
                    [('company_id', '=', company.id)], limit=1)
                if not warehouse:
                    raise UserError(
                        'no warehouse configured for company "%s"'
                        % company.display_name)
                quant = Quant.search([
                    ('product_id', '=', product.id),
                    ('location_id', '=', warehouse.lot_stock_id.id),
                    ('company_id', '=', company.id),
                ], limit=1)
                if quant:
                    if float_compare(quant.quantity, quantity,
                                     precision_digits=4) == 0:
                        return
                    quant.inventory_quantity = quantity
                    quant.action_apply_inventory()
                else:
                    quant = Quant.create({
                        'product_id': product.id,
                        'location_id': warehouse.lot_stock_id.id,
                        'inventory_quantity': quantity,
                    })
                    quant.action_apply_inventory()
        except Exception as error:  # noqa: BLE001 - stock must not block rows
            _logger.exception('Import: stock adjustment failed for product %s',
                              product.id)
            stats['warnings'].append(
                'Stock quantity not applied for product "%s" — %s'
                % (product.display_name, _error_message(error)))

    # ------------------------------------------------------------------ #
    # Debtors
    # ------------------------------------------------------------------ #

    def _commit_debtors(self, chunk, headers, mapping, company, stats):
        Partner = self.env['res.partner'].sudo().with_company(company)
        prepared = self._prepare_rows(chunk, headers, mapping, 'debtor')

        codes = {row['customer_code'] for _n, row, _w in prepared
                 if row.get('customer_code')}
        names = {row['business_name'] for _n, row, _w in prepared
                 if row.get('business_name')}
        by_code = {}
        if codes:
            found = Partner.with_context(active_test=False).search([
                ('parent_id', '=', False), ('ref', 'in', list(codes))])
            by_code = {p.ref: p for p in found if p.ref}
        by_name = {}
        if names:
            found = Partner.with_context(active_test=False).search([
                ('parent_id', '=', False), ('name', 'in', list(names))])
            for partner in found:
                by_name.setdefault(partner.name, []).append(partner)

        seen_keys = set()
        for row_number, row, warnings in prepared:
            stats['warnings'].extend(warnings)
            name = row.get('business_name')
            if not name:
                stats['skipped'] += 1
                stats['warnings'].append(
                    'Row %d: skipped — no Business Name value.' % row_number)
                continue
            key = row.get('customer_code') or name
            if key in seen_keys:
                stats['warnings'].append(
                    'Row %d: duplicate key "%s" inside the file — the last '
                    'row wins.' % (row_number, key))
            seen_keys.add(key)
            partner = None
            if row.get('customer_code'):
                # the code is the upsert key: an unknown code creates a new
                # debtor — never a name guess that could overwrite another
                # account
                partner = by_code.get(row['customer_code'])
            else:
                matches = by_name.get(name) or []
                if len(matches) > 1:
                    stats['errors'].append({
                        'row': row_number,
                        'message': 'Several partners are called "%s" — map '
                                   'the Customer Code column to import '
                                   'safely.' % name,
                    })
                    continue
                partner = matches[0] if matches else None
            is_new = partner is None
            try:
                with self.env.cr.savepoint():
                    if is_new:
                        partner = Partner.create(self._partner_vals(row, True))
                    else:
                        vals = self._partner_vals(row, False)
                        if vals:
                            partner.write(vals)
                    self._apply_contact(partner, row, stats, row_number)
            except Exception as error:  # noqa: BLE001 - reported per row
                _logger.exception('Import: debtor row %s failed', row_number)
                stats['errors'].append({
                    'row': row_number,
                    'message': _error_message(error),
                })
                continue
            if is_new:
                # later rows in this chunk must find this record too
                if partner.ref:
                    by_code[partner.ref] = partner
                by_name.setdefault(partner.name, []).append(partner)
            stats['created' if is_new else 'updated'] += 1

    def _partner_vals(self, row, create):
        vals = {}
        direct = {
            'business_name': 'name',
            'customer_code': 'ref',
            'phone': 'phone',
            'mobile': 'mobile',
            'email': 'email',
            'vat': 'vat',
            'street': 'street',
            'city': 'city',
            'zip': 'zip',
            'credit_limit': 'credit_limit',
            'current_balance': 'vuma_import_opening_balance',
            'notes': 'comment',
        }
        for key, field in direct.items():
            if key in row and row[key] is not None:
                vals[field] = row[key]
        if create:
            vals['customer_rank'] = 1
            # Odoo 20 computes is_company (own commercial entity + a valid
            # VAT); the export has no VAT column, so the flag is left to
            # Odoo rather than written and silently dropped.
        terms = row.get('payment_terms')
        if terms:
            Term = self.env['account.payment.term'].sudo()
            term = Term.search([('name', '=ilike', terms)], limit=1)
            if not term:
                term = Term.create({'name': terms})
            vals['property_payment_term_id'] = term.id
        return vals

    def _apply_contact(self, partner, row, stats, row_number):
        """Keep the debtor's first contact partner in step with the file.

        The row itself defines the business/contact split (Odoo 20 computes
        ``is_company`` from a VAT heuristic the import cannot set), so the
        child is attached whenever the file carries a contact name.
        ``vuma_retail_ops`` requires an e-mail on customer contacts: the
        row's e-mail is handed to the child, and without one the contact
        is skipped with a warning instead of failing the whole row.
        """
        contact_name = row.get('contact_person')
        if not contact_name:
            return
        contacts = partner.child_ids.filtered(
            lambda child: child.type == 'contact').sorted('id')
        if contacts:
            if contacts[0].name != contact_name:
                contacts[0].name = contact_name
            return
        email = row.get('email')
        if not email:
            stats['warnings'].append(
                'Row %d: contact "%s" skipped — the customer rules '
                'require an email on contacts.' % (row_number, contact_name))
            return
        try:
            with self.env.cr.savepoint():
                self.env['res.partner'].sudo().create({
                    'name': contact_name,
                    'type': 'contact',
                    'email': email,
                    'parent_id': partner.id,
                })
        except Exception as error:  # noqa: BLE001 - warning, not fatal
            _logger.exception(
                'Import: contact of row %s could not be saved', row_number)
            stats['warnings'].append(
                'Row %d: contact "%s" not saved — %s'
                % (row_number, contact_name, _error_message(error)))


def _error_message(error):
    """Compact, log-friendly message for the result panel."""
    message = str(error).strip() or error.__class__.__name__
    message = message.split('\n')[0]
    return message[:300]
