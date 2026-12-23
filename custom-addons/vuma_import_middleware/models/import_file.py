# -*- coding: utf-8 -*-
"""Uploaded spreadsheet: parse once, preview live, commit in chunks.

The record keeps the raw file (as an attachment), the detected header row
and column names, so preview and commit re-read the same file deterministically
— column names are mapped by index, never re-guessed.
"""
import json
import logging

from odoo import Command, api, fields, models, _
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
        [('product', 'Products'), ('debtor', 'Debtors'), ('creditor', 'Creditors')],
        required=True, default='product')
    header_row = fields.Integer(default=1)
    headers_json = fields.Text(string='Columns')
    row_count = fields.Integer(default=0)
    state = fields.Selection(
        [('parsed', 'Parsed'), ('committed', 'Committed')],
        default='parsed')
    matched_profile_id = fields.Many2one(
        'vuma.import.profile', string='Mapping profile', ondelete='set null')
    company_id = fields.Many2one(
        'res.company', string='Upload To Company', required=True,
        default=lambda self: self.env.company,
        help='The company whose products/stock/debtors/creditors this upload '
             'is written to. Chosen under Uploads before the file is committed.')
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
                'multiple': target['key'] in transform.MULTI_SOURCE_TARGETS,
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
    def create_from_upload(self, filename, blob, company=None):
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
            'company_id': (company or self.env.company).id,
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
        if schema_type not in ('product', 'debtor', 'creditor'):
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
        preview = transform.build_preview(
            self.schema_type, self._headers(), rows, mapping)
        # Every imported row belongs to the company selected for this upload
        # (Trade Rite / Siyaya DC); show it so the user can confirm the target.
        company = self.company_id or self.env.company
        if preview['columns']:
            preview['columns'].append({
                'key': '_company', 'label': 'Company',
                'source': 'Upload target',
            })
            for row in preview['rows']:
                row.append(company.display_name)
        return preview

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
                 'errors': [], 'warnings': [],
                 'company': company.display_name, 'companyId': company.id}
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
            'company': company.display_name,
            'companyId': company.id,
            'errors': stats['errors'][:MAX_REPORTED],
            'errorCount': len(stats['errors']),
            'warnings': stats['warnings'][:MAX_REPORTED],
            'warningCount': len(stats['warnings']),
        }
        vals = {'state': 'committed', 'result_json': json.dumps(result),
                'company_id': company.id}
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
        elif schema_type == 'creditor':
            self._commit_creditors(chunk, headers, mapping, company, stats)
        else:
            self._commit_debtors(chunk, headers, mapping, company, stats)

    def _prepare_rows(self, chunk, headers, mapping, schema_type):
        """Raw rows -> (row_number, {target: cleaned value}, warnings)."""
        definitions = transform.TARGETS_BY_KEY[schema_type]
        by_target = transform.ordered_sources(headers, mapping)
        prepared = []
        for row_number, values in chunk:
            row = {}
            warnings = []
            for target, entries in by_target.items():
                definition = definitions.get(target)
                if not definition:
                    continue
                for _prio, index, _header in entries:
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
                        break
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
                    else:
                        if product.company_id and product.company_id != company:
                            raise UserError(
                                'product "%s" belongs to company "%s"; this '
                                'upload is for "%s".' % (
                                    product.display_name,
                                    product.company_id.display_name,
                                    company.display_name))
                        if not product.company_id:
                            vals['company_id'] = company.id
                        if vals:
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
        vals = {'company_id': company.id}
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
                        partner = Partner.create(self._partner_vals(
                            row, True, company, creditor=False, stats=stats,
                            row_number=row_number))
                    else:
                        vals = self._partner_vals(
                            row, False, company, creditor=False, stats=stats,
                            row_number=row_number)
                        if vals:
                            partner.write(vals)
                    self._apply_contact(
                        partner, row, stats, row_number, company=company,
                        creditor=False)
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

    def _resolve_route_area(self, row, company):
        """Find-or-create the customer's area/zone and route from the upload."""
        vals = {}
        area_name = (row.get('route_area') or '').strip()
        route_name = (row.get('route') or '').strip()
        if not area_name and not route_name:
            return vals
        Area = self.env['vuma.route.area'].sudo()
        Route = self.env['vuma.route'].sudo()
        area = Area
        if area_name:
            area = Area.search([('name', '=ilike', area_name)], limit=1)
            if not area:
                area = Area.create({'name': area_name})
        route = Route
        if route_name:
            domain = [('name', '=ilike', route_name),
                      ('company_id', 'in', [company.id, False])]
            if area:
                domain.append(('area_id', '=', area.id))
            route = Route.search(domain, limit=1)
            if not route:
                if not area:
                    area = Area.search([('name', '=ilike', route_name)], limit=1)
                    if not area:
                        area = Area.create({'name': route_name})
                route = Route.create({
                    'name': route_name,
                    'area_id': area.id,
                    'company_id': company.id,
                })
            elif not area:
                area = route.area_id
        if route:
            vals['vuma_route_id'] = route.id
            vals['vuma_area_id'] = route.area_id.id
        elif area:
            vals['vuma_area_id'] = area.id
        return vals

    def _commit_creditors(self, chunk, headers, mapping, company, stats):
        """Upsert suppliers / creditors, keeping the upload company as reference."""
        Partner = self.env['res.partner'].sudo().with_company(company)
        prepared = self._prepare_rows(chunk, headers, mapping, 'creditor')

        codes = {row['supplier_code'] for _n, row, _w in prepared
                 if row.get('supplier_code')}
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
                ('parent_id', '=', False), ('name', 'in', list(names)),
                ('supplier_rank', '>', 0)])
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
            key = row.get('supplier_code') or name
            if key in seen_keys:
                stats['warnings'].append(
                    'Row %d: duplicate key "%s" inside the file — the last '
                    'row wins.' % (row_number, key))
            seen_keys.add(key)
            partner = None
            if row.get('supplier_code'):
                partner = by_code.get(row['supplier_code'])
            else:
                matches = by_name.get(name) or []
                if len(matches) > 1:
                    stats['errors'].append({
                        'row': row_number,
                        'message': 'Several suppliers are called "%s" — map '
                                   'the Supplier Code column to import '
                                   'safely.' % name,
                    })
                    continue
                partner = matches[0] if matches else None
            is_new = partner is None
            try:
                with self.env.cr.savepoint():
                    if is_new:
                        partner = Partner.create(self._partner_vals(
                            row, True, company, creditor=True, stats=stats,
                            row_number=row_number))
                    else:
                        vals = self._partner_vals(
                            row, False, company, creditor=True, stats=stats,
                            row_number=row_number)
                        if vals:
                            partner.write(vals)
                    self._apply_contact(
                        partner, row, stats, row_number, company=company,
                        creditor=True)
            except Exception as error:  # noqa: BLE001 - reported per row
                _logger.exception('Import: creditor row %s failed', row_number)
                stats['errors'].append({
                    'row': row_number,
                    'message': _error_message(error),
                })
                continue
            if is_new:
                if partner.ref:
                    by_code[partner.ref] = partner
                by_name.setdefault(partner.name, []).append(partner)
            stats['created' if is_new else 'updated'] += 1

    def _resolve_creditor_group(self, name):
        """Find-or-create a Creditor Group classification."""
        Group = self.env['vuma.partner.classification'].sudo()
        group = Group.search([
            ('scope', '=', 'creditor'),
            ('kind', '=', 'group'),
            ('name', '=ilike', name),
        ], limit=1)
        if not group:
            group = Group.create({
                'name': name,
                'scope': 'creditor',
                'kind': 'group',
            })
        return group

    def _resolve_supplier_group(self, name):
        """Find-or-create a Supplier Group (the Customer Groups mirror)."""
        Group = self.env['vuma.supplier.group'].sudo()
        group = Group.search([('name', '=ilike', name)], limit=1)
        if not group:
            group = Group.create({'name': name})
        return group

    def _resolve_currency(self, code):
        """Find an existing res.currency by code/name or symbol."""
        code = (code or '').strip()
        if not code:
            return None
        Currency = self.env['res.currency'].sudo()
        currency = Currency.search([('name', '=ilike', code)], limit=1)
        if not currency:
            currency = Currency.search([('symbol', '=', code)], limit=1)
        if not currency:
            currency = Currency.search([('name', 'ilike', code)], limit=1)
        return currency

    def _partner_vals(self, row, create, company=None, creditor=False,
                      stats=None, row_number=None):
        company = company or self.env.company
        fields_available = self.env['res.partner']._fields
        vals = {'vuma_company_id': company.id}
        direct = {
            'business_name': 'name',
            'phone': 'phone',
            'mobile': 'mobile',
            'work_number': 'work_number',
            'fax': 'fax',
            'email': 'email',
            'vat': 'vat',
            'street': 'street',
            'city': 'city',
            'zip': 'zip',
            'credit_limit': 'credit_limit',
            'current_balance': 'vuma_import_opening_balance',
            'currency': 'vuma_import_currency',
            'exchange_rate': 'vuma_import_exchange_rate',
            'pcn_sort': 'vuma_pcn_sort',
            'notes': 'comment',
        }
        if creditor:
            direct['supplier_code'] = 'ref'
            direct['supplier_credit_limit'] = 'vuma_supplier_credit_limit'
        else:
            direct['customer_code'] = 'ref'
        for key, field in direct.items():
            if key in row and row[key] is not None and field in fields_available:
                vals[field] = row[key]
        if creditor:
            vals['supplier_rank'] = 1
            supplier_type = _clean_supplier_type(row.get('supplier_type'))
            if supplier_type and 'vuma_supplier_type' in fields_available:
                vals['vuma_supplier_type'] = supplier_type
            elif row.get('supplier_type') and stats is not None:
                stats['warnings'].append(
                    'Row %s: supplier type "%s" is not Direct Supplier or '
                    'Buying Group — left unchanged.' % (
                        row_number, row['supplier_type']))
            group_name = row.get('creditor_group')
            if group_name:
                group = self._resolve_creditor_group(group_name)
                vals['vuma_creditor_group_ids'] = [Command.link(group.id)]
                if 'vuma_supplier_group_ids' in fields_available:
                    supplier_group = self._resolve_supplier_group(group_name)
                    vals['vuma_supplier_group_ids'] = [
                        Command.link(supplier_group.id)]
            currency = row.get('currency')
            if currency and 'property_purchase_currency_id' in fields_available:
                currency_rec = self._resolve_currency(currency)
                if currency_rec:
                    vals['property_purchase_currency_id'] = currency_rec.id
                elif stats is not None:
                    stats['warnings'].append(
                        'Row %s: currency "%s" was not found — the currency '
                        'code was kept for reference only.' % (
                            row_number, currency))
        else:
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
            if creditor:
                vals['property_supplier_payment_term_id'] = term.id
            else:
                vals['property_payment_term_id'] = term.id
        if not creditor:
            vals.update(self._resolve_route_area(row, company))
        return vals

    def _contact_slot_values(self, row, slot, creditor):
        """Values for one contact slot from the mapped row, or {}."""
        if slot == 1:
            name = row.get('contact_person')
        else:
            name = row.get('contact_%d_name' % slot)
        data = {}
        if name:
            data['name'] = name
        for suffix, field in (
                ('email', 'email'), ('phone', 'phone'),
                ('work_number', 'work_number'), ('mobile', 'mobile'),
                ('fax', 'fax'), ('position', 'function'),
                ('notes', 'comment')):
            value = row.get('contact_%d_%s' % (slot, suffix))
            if value is None and slot == 1:
                if suffix == 'email':
                    value = row.get('email')
                elif suffix == 'phone':
                    value = row.get('phone')
                elif suffix == 'work_number':
                    value = row.get('work_number')
                elif suffix == 'mobile':
                    value = row.get('mobile')
                elif suffix == 'fax':
                    value = row.get('fax')
            if value is not None:
                data[field] = value
        if data and not data.get('name'):
            # Naming is required on res.partner; a details-only slot still
            # gets a stable fallback name so no contact information is lost.
            data['name'] = 'Contact %d' % slot
        return data

    def _apply_contact(self, partner, row, stats, row_number, company=None,
                       creditor=False):
        """Create or update the supplier / debtor contact children.

        Up to 15 contact slots from the file are stored as ordinary child
        partners (``type='contact'``).  Slot 1 uses ``contact_person`` and
        inherits the account-level email / phone / mobile / fax when the file
        has no contact-specific values.  Each slot can carry its own email,
        phone, work number, mobile, fax, job title and notes.

        ``vuma_retail_ops`` requires an e-mail on *customer* contacts: a new
        debtor contact without one is skipped with a warning instead of
        failing the whole row.  Supplier contacts do not have that rule.
        """
        contacts = list(partner.child_ids.filtered(
            lambda child: child.type == 'contact').sorted('id'))
        assigned = set()
        fields_available = self.env['res.partner']._fields
        for slot in range(1, transform.MAX_CONTACTS + 1):
            data = self._contact_slot_values(row, slot, creditor)
            if not data:
                continue
            name = data.get('name')
            contact = None
            if slot == 1 and contacts:
                contact = contacts[0]
            else:
                named = next(
                    (c for c in contacts
                     if c.id not in assigned and c.name == name), None)
                if named is None and len(contacts) >= slot \
                        and contacts[slot - 1].id not in assigned:
                    named = contacts[slot - 1]
                contact = named
            email = data.get('email')
            if not creditor and not email and contact is None:
                stats['warnings'].append(
                    'Row %d: contact "%s" skipped — the customer rules '
                    'require an email on contacts.' % (row_number, name))
                continue
            try:
                with self.env.cr.savepoint():
                    if contact is None:
                        vals = {
                            'name': name,
                            'type': 'contact',
                            'parent_id': partner.id,
                        }
                        if company and 'vuma_company_id' in fields_available:
                            vals['vuma_company_id'] = company.id
                        for field, value in data.items():
                            if field != 'name' and field in fields_available:
                                vals[field] = value
                        new_contact = self.env['res.partner'].sudo().create(
                            vals)
                        contacts.append(new_contact)
                        contact = new_contact
                    else:
                        vals = {
                            field: value for field, value in data.items()
                            if field in fields_available
                        }
                        if company and 'vuma_company_id' in fields_available:
                            vals['vuma_company_id'] = company.id
                        if vals:
                            contact.write(vals)
                    assigned.add(contact.id)
            except Exception as error:  # noqa: BLE001 - warning, not fatal
                _logger.exception(
                    'Import: contact %s of row %s could not be saved',
                    slot, row_number)
                stats['warnings'].append(
                    'Row %d: contact "%s" not saved — %s'
                    % (row_number, name, _error_message(error)))


def _clean_supplier_type(value):
    """Normalise the Arch supplier Type column to vuma_supplier_type."""
    text = transform.normalize(value)
    if not text:
        return None
    if 'buying' in text or 'group' in text or text in ('bg', 'g'):
        return 'buying_group'
    if 'direct' in text or text in (
            'supplier', 'creditor', 'vendor', 'trade', 'local', 's', 'd',
            'c'):
        return 'direct'
    return None


def _error_message(error):
    """Compact, log-friendly message for the result panel."""
    message = str(error).strip() or error.__class__.__name__
    message = message.split('\n')[0]
    return message[:300]
