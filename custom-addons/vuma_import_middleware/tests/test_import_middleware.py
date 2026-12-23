# -*- coding: utf-8 -*-
"""Tests for the Vuma import middleware.

The fixtures mimic an Arch export: title rows above the header row, the
Arch column headers, currency strings such as 'R25.99', boolean tokens
such as 'Y'/'1', and barcodes that Excel would otherwise turn into
floats.  Covered end to end: header detection, auto-map from rules and
from the seeded profiles, value cleaning, preview, product/debtor
upserts, stock as an absolute quantity, and the HTTP layer.
"""
import io

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.vuma_import_middleware.utils import spreadsheet, transform

MODULE = 'vuma_import_middleware'

PRODUCT_HEADERS = [
    'Product Code', 'Description', 'Base Product Code',
    'Landed Cost Price (Excl)', 'Ave Cost (Excl)',
    'Selling Price (Incl)', 'Stock on Hand', 'Department Name',
    'Level1 Description', 'Level2 Description', 'Till Item',
    'Stock Contolled', 'Discontinued',
]

DEBTOR_HEADERS = [
    'Number', 'Account Name', 'Contact Name', 'Telephone No', 'Email',
    'Total Balance', 'Credit Limit', 'Terms',
]

CREDITOR_HEADERS = [
    'Supplier Code', 'Supplier Name', 'Contact Name', 'Telephone No', 'Email',
    'Total Balance', 'Credit Limit', 'Terms',
]

SUPPLIER_HEADERS = [
    'Number', 'Account Name', 'Contact1', 'Contact2', 'Group', 'Group Name',
    'Type', 'Telephone No', 'Fax No', 'Currency', 'Exchange Rate',
    'Total Balance', 'PCNSort',
]

XLSX_MIME = ('application/vnd.openxmlformats-officedocument.'
             'spreadsheetml.sheet')


def make_xlsx(rows):
    """Serialise *rows* into an in-memory .xlsx workbook."""
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def product_rows():
    """Two title rows, the Arch header and two realistic data rows."""
    return [
        ['Arch Product Export'],
        ['Generated 2026-01-15'],
        list(PRODUCT_HEADERS),
        ['001', 'Cola 500ml', '', 10.5, 11.0, 'R25.99', 7,
         'Groceries', 'Drinks', 'Cold Drinks', 'Y', '1', ''],
        ['6300000001234', 'Brown Bread', '001', '8,50', 9.0, 18.75, 3,
         'Groceries', 'Bakery', 'Bread', 'N', '0', 'No'],
    ]


def debtor_rows():
    """Title row, Arch debtor header and two data rows."""
    return [
        ['Arch Debtor List'],
        list(DEBTOR_HEADERS),
        ['C001', 'ACME Traders (Pty) Ltd', 'Jane Doe', '0115551234',
         'jane@acmetraders.co.za', 'R12,500.55', 5000, '30 Days'],
        ['C002', 'Beta Stores', 'John Smith', '', '', '(250.00)', '', 'COD'],
    ]


def creditor_rows():
    """Supplier/creditor export with a title row and two data rows."""
    return [
        ['Arch Creditor List'],
        list(CREDITOR_HEADERS),
        ['S001', 'Supplier One (Pty) Ltd', 'Sarah Moyo', '0117778888',
         'sarah@supplierone.co.za', 'R4,200.00', 10000, '30 Days'],
        ['S002', 'Supplier Two', 'Peter Ncube', '', '', 'R0.00', '', 'COD'],
    ]


@tagged('post_install', '-at_install', MODULE)
class TestImportUtils(TransactionCase):
    """Parsing, header detection, auto-map, cleaning — no writes."""

    def test_customer_file_columns_all_mapped(self):
        headers = [
            'Number', 'Account Name', 'Contact Name', 'Group Name',
            'Telephone No', 'Total Balance', 'Credit Limit', 'Group',
            'Terms', 'Region',
        ]
        mapping, confidences = transform.auto_map(headers, 'debtor')
        self.assertEqual(mapping, {
            'Number': 'customer_code',
            'Account Name': 'business_name',
            'Contact Name': 'contact_person',
            'Group Name': 'route_area',
            'Telephone No': 'phone',
            'Total Balance': 'current_balance',
            'Credit Limit': 'credit_limit',
            'Group': 'route_area',
            'Terms': 'payment_terms',
            'Region': 'route_area',
        })
        self.assertNotIn('route', mapping.values())
        self.assertEqual(confidences['Group Name']['via'], 'rule')
        self.assertEqual(confidences['Group']['via'], 'rule')
        self.assertEqual(confidences['Region']['via'], 'rule')
        self.assertEqual(transform.detect_schema(headers), 'debtor')

        # Region wins when present; Group Name then Group are fallbacks.
        rows = [
            ['C201', 'Alpha', 'A', 'Retail Group', '0111', 10, 100, 'G1',
             'COD', 'Harare North'],
            ['C202', 'Beta', 'B', 'Bulawayo', '0112', 20, 200, 'G2',
             'COD', ''],
            ['C203', 'Gamma', 'C', '', '0113', 30, 300, 'Mutare',
             'COD', ''],
        ]
        preview = transform.build_preview('debtor', headers, rows, mapping)
        keys = [column['key'] for column in preview['columns']]
        area_index = keys.index('route_area')
        self.assertEqual(preview['columns'][area_index]['source'],
                         'Region / Group Name / Group')
        self.assertEqual([row[area_index] for row in preview['rows']],
                         ['Harare North', 'Bulawayo', 'Mutare'])

    def test_stock_and_partner_lists_show_company(self):
        partner = self.env['res.partner'].get_view(view_type='list')
        self.assertIn('vuma_company_id', partner.get('arch') or '')
        stock_view = self.env.ref('stock.product_product_stock_tree')
        view = self.env['product.product'].get_view(
            view_id=stock_view.id, view_type='list')
        self.assertIn('company_id', view.get('arch') or '')

    def test_parse_detects_header_row_and_schema(self):
        info = spreadsheet.parse_file(
            make_xlsx(product_rows()), 'arch_products.xlsx')
        self.assertEqual(info['header_row'], 3)
        self.assertEqual(info['headers'], PRODUCT_HEADERS)
        self.assertEqual(info['row_count'], 2)
        self.assertEqual(len(info['preview']), 2)
        self.assertEqual(info['samples']['Product Code'], '001')
        self.assertEqual(transform.detect_schema(info['headers']), 'product')

    def test_parse_csv(self):
        blob = ('Product Code,Description,Selling Price (Incl)\n'
                '001,Widget,10.00\n').encode()
        info = spreadsheet.parse_file(blob, 'items.csv')
        self.assertEqual(info['header_row'], 1)
        self.assertEqual(info['headers'], [
            'Product Code', 'Description', 'Selling Price (Incl)'])
        self.assertEqual(info['row_count'], 1)

    def test_parse_scientific_barcode_stays_text(self):
        rows = [
            ['Product Code', 'Description'],
            [6.3e11, 'From Excel float'],
            ['6.3E+11', 'From CSV string'],
        ]
        info = spreadsheet.parse_file(make_xlsx(rows), 'codes.xlsx')
        # raw preview keeps the cell, cleaning is what guarantees text
        self.assertEqual(
            transform.clean_string(info['preview'][0][0]), '630000000000')
        self.assertEqual(
            transform.clean_string(info['preview'][1][0]), '630000000000')

    def test_rejects_non_spreadsheets(self):
        File = self.env['vuma.import.file']
        with self.assertRaises(UserError):
            File.create_from_upload('notes.txt', b'a,b\n1,2\n')
        with self.assertRaises(UserError):
            File.create_from_upload('fake.xlsx', b'this is not a zip file')
        with self.assertRaises(UserError):
            File.create_from_upload(
                'huge.csv', b'x' * (spreadsheet.MAX_FILE_BYTES + 1))

    def test_auto_map_product_rules(self):
        mapping, confidences = transform.auto_map(PRODUCT_HEADERS, 'product')
        self.assertEqual(mapping, {
            'Product Code': 'barcode',
            'Description': 'product_name',
            'Base Product Code': 'parent_barcode',
            'Landed Cost Price (Excl)': 'cost_price_excl',
            'Ave Cost (Excl)': 'avg_cost_excl',
            'Selling Price (Incl)': 'selling_price_incl',
            'Stock on Hand': 'stock_quantity',
            'Department Name': 'category',
            'Level1 Description': 'sub_category_1',
            'Level2 Description': 'sub_category_2',
            'Till Item': 'till_item',
            'Stock Contolled': 'stock_controlled',
            'Discontinued': 'discontinued',
        })
        self.assertEqual(confidences['Product Code']['via'], 'rule')

    def test_auto_map_debtor_rules(self):
        mapping, _conf = transform.auto_map(DEBTOR_HEADERS, 'debtor')
        self.assertEqual(mapping, {
            'Number': 'customer_code',
            'Account Name': 'business_name',
            'Contact Name': 'contact_person',
            'Telephone No': 'phone',
            'Email': 'email',
            'Total Balance': 'current_balance',
            'Credit Limit': 'credit_limit',
            'Terms': 'payment_terms',
        })
        self.assertEqual(
            transform.detect_schema(DEBTOR_HEADERS), 'debtor')

    def test_auto_map_debtor_route_area_and_debtor_number(self):
        headers = ['Debtor Number', 'Account Name', 'Email',
                   'Area / Zone', 'Route']
        mapping, _conf = transform.auto_map(headers, 'debtor')
        self.assertEqual(mapping['Debtor Number'], 'customer_code')
        self.assertEqual(mapping['Area / Zone'], 'route_area')
        self.assertEqual(mapping['Route'], 'route')
        schema = {t['key']: t for t in transform.SCHEMAS['debtor']}
        self.assertEqual(schema['customer_code']['label'],
                         'Debtor / Account Number')
        self.assertEqual(schema['route_area']['group'], 'Route & Area')

    def test_auto_map_creditor_rules(self):
        self.assertEqual(transform.detect_schema(CREDITOR_HEADERS), 'creditor')
        mapping, _conf = transform.auto_map(CREDITOR_HEADERS, 'creditor')
        self.assertEqual(mapping, {
            'Supplier Code': 'supplier_code',
            'Supplier Name': 'business_name',
            'Contact Name': 'contact_person',
            'Telephone No': 'phone',
            'Email': 'email',
            'Total Balance': 'current_balance',
            'Credit Limit': 'supplier_credit_limit',
            'Terms': 'payment_terms',
        })
        # A debtor export still detects as debtor, not creditor.
        self.assertEqual(transform.detect_schema(DEBTOR_HEADERS), 'debtor')

    def test_auto_map_supplier_file_columns(self):
        self.assertEqual(transform.detect_schema(SUPPLIER_HEADERS), 'creditor')
        mapping, conf = transform.auto_map(SUPPLIER_HEADERS, 'creditor')
        self.assertEqual(mapping, {
            'Number': 'supplier_code',
            'Account Name': 'business_name',
            'Contact1': 'contact_person',
            'Contact2': 'contact_2_name',
            'Group': 'creditor_group',
            'Group Name': 'creditor_group',
            'Type': 'supplier_type',
            'Telephone No': 'phone',
            'Fax No': 'fax',
            'Currency': 'currency',
            'Exchange Rate': 'exchange_rate',
            'Total Balance': 'current_balance',
            'PCNSort': 'pcn_sort',
        })
        for header in SUPPLIER_HEADERS:
            self.assertIn(conf[header]['via'], ('rule', 'exact', 'fuzzy'))
        # Group Name wins over Group in the preview, mirroring the customer
        # Group Name / Group fallback.
        rows = [[
            'S020', 'Metro Suppliers', 'Alice', 'Bob', 'G1', 'Metro Group',
            'Buying Group', '0115550000', '0115550001', 'USD', 1.25,
            'R2,500.00', 'A01',
        ]]
        preview = transform.build_preview(
            'creditor', SUPPLIER_HEADERS, rows, mapping)
        keys = [column['key'] for column in preview['columns']]
        group_index = keys.index('creditor_group')
        self.assertEqual(preview['columns'][group_index]['source'],
                         'Group Name / Group')
        self.assertEqual(preview['rows'][0][group_index], 'Metro Group')

    def test_supplier_contact_slots_schema(self):
        keys = {t['key'] for t in transform.SCHEMAS['creditor']}
        self.assertIn('contact_person', keys)
        self.assertIn('contact_2_name', keys)
        self.assertIn('contact_15_name', keys)
        for suffix in ('email', 'phone', 'work_number', 'mobile', 'fax',
                       'position', 'notes'):
            self.assertIn('contact_1_%s' % suffix, keys)
            self.assertIn('contact_15_%s' % suffix, keys)
        mapping, _conf = transform.auto_map([
            'Supplier Code', 'Contact 3 Name', 'Contact 3 Email',
            'Contact 3 Work Number', 'Contact 3 Phone',
            'Contact 15 Mobile', 'Contact 15 Job Title',
        ], 'creditor')
        self.assertEqual(mapping['Contact 3 Name'], 'contact_3_name')
        self.assertEqual(mapping['Contact 3 Email'], 'contact_3_email')
        self.assertEqual(mapping['Contact 3 Work Number'],
                         'contact_3_work_number')
        self.assertEqual(mapping['Contact 3 Phone'], 'contact_3_phone')
        self.assertEqual(mapping['Contact 15 Mobile'], 'contact_15_mobile')
        self.assertEqual(mapping['Contact 15 Job Title'],
                         'contact_15_position')

    def test_auto_map_fuzzy(self):
        mapping, conf = transform.auto_map(
            ['Selling Price Inc', 'Item Name', 'Weightt'], 'product')
        self.assertEqual(
            mapping.get('Selling Price Inc'), 'selling_price_incl')
        self.assertEqual(conf['Selling Price Inc']['via'], 'fuzzy')
        self.assertGreaterEqual(conf['Selling Price Inc']['score'], 0.75)
        # an exact rule still beats the fuzzy pass
        self.assertEqual(mapping.get('Item Name'), 'product_name')
        self.assertEqual(conf['Item Name']['via'], 'rule')
        self.assertEqual(mapping.get('Weightt'), 'weight')
        self.assertEqual(conf['Weightt']['via'], 'fuzzy')

    def test_auto_map_one_target_per_source(self):
        # two columns that both match one target: first (best) wins,
        # the loser stays unmapped instead of silently overwriting
        mapping, _conf = transform.auto_map(
            ['Selling Price (Incl)', 'Selling Price Inc'], 'product')
        self.assertEqual(mapping['Selling Price (Incl)'],
                         'selling_price_incl')
        self.assertNotIn('Selling Price Inc', mapping)

    def test_auto_map_profile_wins_and_ignores(self):
        profile = {
            'lines': [('Product Code', 'barcode'),
                      ('Description', 'product_name')],
            'signature': [transform.normalize(h) for h in PRODUCT_HEADERS],
        }
        mapping, conf = transform.auto_map(
            PRODUCT_HEADERS + ['Supplier SKU'], 'product', profile=profile)
        self.assertEqual(mapping['Product Code'], 'barcode')
        self.assertEqual(mapping['Description'], 'product_name')
        # signature column without a line = explicitly ignored,
        # the built-in rules must not sneak it back in
        self.assertEqual(conf['Selling Price (Incl)']['via'], 'ignored')
        self.assertNotIn('Selling Price (Incl)', mapping)
        # a column the profile has never seen falls through to the rules
        self.assertEqual(conf['Supplier SKU']['via'], 'none')

    def test_match_profile_coverage(self):
        signature = [transform.normalize(h) for h in PRODUCT_HEADERS]
        profiles = [{'id': 1, 'signature': signature, 'lines': [],
                     'last_used': 0.0}]
        # all profile columns present (even with extras) -> match
        picked = transform.match_profile(PRODUCT_HEADERS + ['Colour'],
                                         profiles)
        self.assertEqual(picked['id'], 1)
        # nothing in common -> no match
        self.assertIsNone(transform.match_profile(
            ['Foo', 'Bar', 'Baz'], profiles))
        # 2 of 13 shared columns is far below the 0.6 coverage
        self.assertIsNone(transform.match_profile(
            ['Product Code', 'Description', 'Unrelated', 'Other'],
            profiles))

    def test_cleaning_codes_currency_booleans(self):
        # codes: text, leading zeros, never scientific notation
        self.assertEqual(transform.clean_string('007'), '007')
        self.assertEqual(transform.clean_string(6300000001234.0),
                         '6300000001234')
        self.assertEqual(transform.clean_string('6.3E+11'), '630000000000')
        self.assertEqual(transform.clean_string('123.0'), '123')
        self.assertIsNone(transform.clean_string(''))
        # currency
        self.assertEqual(transform.clean_float('R1 234,56'), 1234.56)
        self.assertEqual(transform.clean_float('R25.99'), 25.99)
        self.assertEqual(transform.clean_float('(150.75)'), -150.75)
        self.assertEqual(transform.clean_float('8,50'), 8.5)
        self.assertEqual(transform.clean_float('1,234.56'), 1234.56)
        self.assertEqual(transform.clean_float(42), 42.0)
        self.assertIsNone(transform.clean_float('abc'))
        self.assertIsNone(transform.clean_float(''))
        # booleans
        for token in ('1', 'true', 'Y', 'yes', 'x', '✓'):
            self.assertIs(transform.clean_bool(token), True, token)
        for token in ('0', 'false', 'No', 'n'):
            self.assertIs(transform.clean_bool(token), False, token)
        self.assertIsNone(transform.clean_bool(''))
        self.assertIsNone(transform.clean_bool('maybe'))

    def test_duplicate_headers_are_disambiguated(self):
        headers = transform.SCHEMAS['product']  # sanity: registry intact
        self.assertTrue(any(t['key'] == 'barcode' for t in headers))
        built = spreadsheet.build_headers(['Name', '', 'Name', ' Name '])
        self.assertEqual(built, ['Name', 'Column 2', 'Name (2)', 'Name (3)'])

    def test_schema_payload_shape(self):
        payload = self.env['vuma.import.file']._schema_payload('product')
        keys = [target['key'] for target in payload['targets']]
        self.assertIn('barcode', keys)
        self.assertIn('product_name', keys)
        required = [t['key'] for t in payload['targets'] if t['required']]
        self.assertEqual(required, ['product_name'])
        self.assertTrue(payload['groups'])
        has_pos = 'available_in_pos' in self.env['product.template']._fields
        self.assertEqual('till_item' in keys, has_pos)

    def test_profile_upsert_replaces_by_name(self):
        Profile = self.env['vuma.import.profile']
        first = Profile.upsert_from(
            'My Arch', 'product', 'Arch', PRODUCT_HEADERS,
            {'Product Code': 'barcode', 'Description': 'product_name'})
        second = Profile.upsert_from(
            'My Arch', 'product', 'Arch', PRODUCT_HEADERS,
            {'Product Code': 'sku'})
        self.assertEqual(first.id, second.id)
        self.assertEqual(len(second.line_ids), 1)
        self.assertEqual(second.line_ids.target_key, 'sku')
        self.assertEqual(second.signature_list()[0], 'product code')
        # the same name may exist once per data set
        other = Profile.upsert_from(
            'My Arch', 'debtor', 'Arch', DEBTOR_HEADERS,
            {'Number': 'customer_code'})
        self.assertNotEqual(first.id, other.id)


@tagged('post_install', '-at_install', MODULE)
class TestImportProducts(TransactionCase):
    """Upload -> preview -> commit for product files."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.File = cls.env['vuma.import.file']
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1)
        cls.has_pos = 'available_in_pos' in cls.env['product.template']._fields

    def _upload(self, rows, name='arch_products.xlsx'):
        return self.File.create_from_upload(name, make_xlsx(rows))

    def test_upload_matches_seeded_arch_profile(self):
        record, payload = self._upload(product_rows())
        self.assertEqual(payload['schemaType'], 'product')
        self.assertEqual(payload['headerRow'], 3)
        self.assertEqual(payload['rowCount'], 2)
        self.assertTrue(payload['profile'],
                        'the seeded Arch Products profile should match')
        self.assertEqual(payload['profile']['name'], 'Arch Products')
        self.assertEqual(payload['mapping']['Product Code'], 'barcode')
        self.assertEqual(payload['confidences']['Product Code']['via'],
                         'profile')

        columns = payload['preview']['columns']
        keys = [column['key'] for column in columns]
        first = payload['preview']['rows'][0]
        self.assertEqual(first[keys.index('barcode')], '001')
        self.assertEqual(first[keys.index('product_name')], 'Cola 500ml')
        self.assertEqual(first[keys.index('cost_price_excl')], 10.5)
        self.assertEqual(first[keys.index('avg_cost_excl')], 11.0)
        self.assertEqual(first[keys.index('selling_price_incl')], 25.99)
        self.assertEqual(first[keys.index('stock_quantity')], 7)
        self.assertEqual(first[keys.index('category')], 'Groceries')
        self.assertEqual(first[keys.index('stock_controlled')], True)
        self.assertIsNone(first[keys.index('discontinued')])

    def test_commit_creates_products_and_categories(self):
        record, payload = self._upload(product_rows())
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['updated'], 0)
        self.assertEqual(stats['errorCount'], 0)

        cola = self.env['product.product'].search([('barcode', '=', '001')])
        self.assertTrue(cola)
        self.assertEqual(cola.name, 'Cola 500ml')
        self.assertEqual(cola.list_price, 25.99)
        # the landed cost column wins over the average cost column
        self.assertEqual(cola.standard_price, 10.5)
        self.assertEqual(cola.categ_id.name, 'Cold Drinks')
        self.assertEqual(cola.categ_id.parent_id.name, 'Drinks')
        self.assertEqual(cola.categ_id.parent_id.parent_id.name, 'Groceries')
        # new products get the department named after their top category
        self.assertTrue(cola.vuma_department_id)
        self.assertEqual(cola.vuma_department_id.name, 'Groceries')
        self.assertTrue(cola.is_storable)
        self.assertTrue(cola.active)
        if self.has_pos:
            self.assertTrue(cola.available_in_pos)

        bread = self.env['product.product'].search(
            [('barcode', '=', '6300000001234')])
        self.assertEqual(bread.name, 'Brown Bread')
        self.assertEqual(bread.standard_price, 8.5)
        self.assertEqual(bread.vuma_parent_barcode, '001')
        self.assertTrue(bread.active)          # Discontinued = No
        if self.has_pos:
            self.assertFalse(bread.available_in_pos)  # Till Item = N

        if self.warehouse:
            self.assertEqual(cola.qty_available, 7)
            # Stock Contolled = 0 on this row: stock is skipped by design
            self.assertEqual(bread.qty_available, 0)
        self.assertTrue(any('not stock controlled' in w
                            for w in stats['warnings']))

    def test_commit_updates_with_absolute_stock(self):
        record, payload = self._upload(product_rows())
        record.action_commit(payload['mapping'], self.company)

        rows = product_rows()
        rows[3] = list(rows[3])
        rows[3][5] = 'R30.00'      # Selling Price (Incl)
        rows[3][6] = 12            # Stock on Hand
        rows[3][12] = 'Yes'        # Discontinued
        record2, payload2 = self._upload(rows, 'arch_products_v2.xlsx')
        stats = record2.action_commit(payload2['mapping'], self.company)
        self.assertEqual(stats['created'], 0)
        self.assertEqual(stats['updated'], 2)

        cola = self.env['product.product'].with_context(
            active_test=False).search([('barcode', '=', '001')])
        self.assertEqual(cola.list_price, 30.0)
        self.assertFalse(cola.active)
        self.assertFalse(cola.product_tmpl_id.active)
        if self.warehouse:
            # absolute: 12, not 7 + 12
            self.assertEqual(cola.qty_available, 12)
        # update without a department column keeps the mapped department
        self.assertEqual(cola.vuma_department_id.name, 'Groceries')

    def test_commit_requires_name_and_key(self):
        # no Product Name column -> refused before touching the DB
        record, payload = self._upload(
            [['Product Code', 'Selling Price (Incl)'],
             ['001', 10.0]],
            'no_name.xlsx')
        self.assertEqual(payload['schemaType'], 'product')
        with self.assertRaises(UserError):
            record.action_commit(payload['mapping'], self.company)
        # preview must still work with an incomplete mapping
        preview = record.action_preview(payload['mapping'])
        self.assertEqual(len(preview['columns']), 3)
        self.assertEqual(preview['columns'][-1]['label'], 'Company')
        self.assertEqual(preview['rows'][0][-1], self.company.display_name)

        # no Barcode and no SKU column -> refused (nothing to match on)
        record2, payload2 = self._upload(
            [['Description', 'Selling Price (Incl)'],
             ['Widget', 10.0]],
            'no_key.xlsx')
        with self.assertRaises(UserError):
            record2.action_commit(payload2['mapping'], self.company)
        # an empty mapping previews fine too (just no columns)
        self.assertEqual(record2.action_preview({})['columns'], [])

    def test_bad_rows_are_reported_not_fatal(self):
        rows = [
            list(PRODUCT_HEADERS),
            ['001', 'Good Product', '', 5.0, 5.0, 'R10.00', 1,
             'G', 'L1', 'L2', 'Y', '1', ''],
            ['002', '', '', '', '', '', '', '', '', '', '', '', ''],
        ]
        record, payload = self._upload(rows, 'partial.xlsx')
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['errorCount'], 1)
        self.assertEqual(stats['errors'][0]['row'], 3)
        self.assertTrue(self.env['product.product'].search(
            [('barcode', '=', '001')]))

    def test_duplicate_barcode_in_one_file_updates(self):
        rows = [
            list(PRODUCT_HEADERS),
            ['001', 'First Name', '', 5.0, 5.0, '10.00', 1,
             'G', '', '', 'Y', '1', ''],
            ['001', 'Renamed Product', '', 6.0, 6.0, '12.00', 2,
             'G', '', '', 'Y', '1', ''],
        ]
        record, payload = self._upload(rows, 'duplicates.xlsx')
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['updated'], 1)
        self.assertTrue(any('duplicate' in w for w in stats['warnings']))
        products = self.env['product.product'].with_context(
            active_test=False).search([('barcode', '=', '001')])
        self.assertEqual(len(products), 1)
        self.assertEqual(products.name, 'Renamed Product')

    def test_csv_roundtrip(self):
        blob = ('Product Code,Description,Selling Price (Incl),'
                'Stock on Hand\n'
                '001,CSV Widget,10.00,4\n').encode()
        record, payload = self.File.create_from_upload('items.csv', blob)
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        product = self.env['product.product'].search([('barcode', '=', '001')])
        self.assertEqual(product.name, 'CSV Widget')
        self.assertEqual(product.list_price, 10.0)

    def test_commit_writes_to_chosen_company(self):
        other_company = self.env['res.company'].create({
            'name': 'Import Target Company Test'})
        rows = [
            list(PRODUCT_HEADERS),
            ['IMP-CO2', 'Company Two Widget', '', 5.0, 5.0, 'R12.00', '',
             'G', '', '', 'N', '1', ''],
        ]
        record, payload = self._upload(rows, 'company_two.xlsx')
        stats = record.action_commit(payload['mapping'], other_company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['companyId'], other_company.id)
        self.assertEqual(stats['company'], other_company.name)
        product = self.env['product.product'].search(
            [('barcode', '=', 'IMP-CO2')], limit=1)
        self.assertTrue(product)
        self.assertEqual(product.company_id, other_company)
        record.invalidate_recordset()
        self.assertEqual(record.company_id, other_company)

    def test_automap_switches_data_set(self):
        record, payload = self._upload(product_rows())
        self.assertEqual(record.schema_type, 'product')
        debtor_payload = record.action_automap(record.id, 'debtor')
        self.assertEqual(debtor_payload['schemaType'], 'debtor')
        self.assertEqual(record.schema_type, 'debtor')
        # whatever auto-map suggests must be debtor targets only, and the
        # product file does not match the debtor profile
        debtor_keys = {target['key'] for target in transform.SCHEMAS['debtor']}
        self.assertTrue(
            set(debtor_payload['mapping'].values()) <= debtor_keys)
        self.assertIsNone(debtor_payload['profile'])


@tagged('post_install', '-at_install', MODULE)
class TestImportDebtors(TransactionCase):
    """Upload -> commit for debtor files."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.File = cls.env['vuma.import.file']
        cls.company = cls.env.company

    def _upload(self, rows, name='arch_debtors.xlsx'):
        return self.File.create_from_upload(name, make_xlsx(rows))

    def test_upload_matches_seeded_arch_profile(self):
        _record, payload = self._upload(debtor_rows())
        self.assertEqual(payload['schemaType'], 'debtor')
        self.assertEqual(payload['headerRow'], 2)
        self.assertTrue(payload['profile'])
        self.assertEqual(payload['profile']['name'], 'Arch Debtors')
        self.assertEqual(payload['confidences']['Number']['via'], 'profile')

    def test_commit_creates_debtors(self):
        record, payload = self._upload(debtor_rows())
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['errorCount'], 0)

        Partner = self.env['res.partner']
        acme = Partner.search([('ref', '=', 'C001')], limit=1)
        self.assertTrue(acme)
        self.assertEqual(acme.name, 'ACME Traders (Pty) Ltd')
        self.assertEqual(acme.vuma_company_id, self.company)
        self.assertEqual(acme.phone, '0115551234')
        self.assertEqual(acme.vuma_import_opening_balance, 12500.55)
        self.assertEqual(acme.credit_limit, 5000.0)
        self.assertEqual(acme.customer_rank, 1)
        # is_company itself is Odoo 20's stored VAT-based compute and is
        # not importable — the contact child proves the business/contact
        # split instead
        self.assertEqual(
            acme.property_payment_term_id.name, '30 Days')
        contact = acme.child_ids.filtered(lambda c: c.type == 'contact')
        self.assertEqual(len(contact), 1)
        self.assertEqual(contact.name, 'Jane Doe')
        self.assertEqual(contact.email, 'jane@acmetraders.co.za')

        beta = Partner.search([('ref', '=', 'C002')], limit=1)
        self.assertEqual(beta.vuma_import_opening_balance, -250.0)
        self.assertFalse(beta.phone)          # blank = left at the default
        self.assertEqual(beta.property_payment_term_id.name, 'COD')
        # no e-mail in the row: the contact is skipped with a warning
        # (vuma_retail_ops requires an e-mail on customer contacts)
        self.assertFalse(beta.child_ids.filtered(lambda c: c.type == 'contact'))
        self.assertTrue(any('contact "John Smith"' in w
                            for w in stats['warnings']))
        # payment terms are found by name, never duplicated
        self.assertEqual(
            self.env['account.payment.term'].search_count(
                [('name', '=ilike', 'COD')]),
            1)

    def test_commit_assigns_customer_area_and_route(self):
        rows = [
            ['Arch Debtor List'],
            ['Debtor Number', 'Account Name', 'Email', 'Area / Zone', 'Route'],
            ['C101', 'Route Customer One', 'one@example.com',
             'Harare North', 'Route 12 - CBD'],
            ['C102', 'Route Customer Two', 'two@example.com',
             'Harare North', 'Route 12 - CBD'],
        ]
        record, payload = self._upload(rows, 'debtors_routes.xlsx')
        self.assertEqual(payload['mapping']['Area / Zone'], 'route_area')
        self.assertEqual(payload['mapping']['Route'], 'route')
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['errorCount'], 0)

        area = self.env['vuma.route.area'].search(
            [('name', '=', 'Harare North')], limit=1)
        route = self.env['vuma.route'].search([
            ('name', '=', 'Route 12 - CBD'), ('area_id', '=', area.id)], limit=1)
        self.assertTrue(area and route)
        self.assertEqual(route.company_id, self.company)
        one = self.env['res.partner'].search([('ref', '=', 'C101')], limit=1)
        two = self.env['res.partner'].search([('ref', '=', 'C102')], limit=1)
        self.assertEqual(one.vuma_route_id, route)
        self.assertEqual(one.vuma_area_id, area)
        self.assertEqual(two.vuma_route_id, route)
        self.assertEqual(route.partner_count, 2)

        # A later file with the same route name and area reuses the route.
        rows2 = [
            ['Debtor Number', 'Account Name', 'Email', 'Area / Zone', 'Route'],
            ['C103', 'Route Customer Three', 'three@example.com',
             'Harare North', 'Route 12 - CBD'],
        ]
        record2, payload2 = self._upload(rows2, 'debtors_routes_2.xlsx')
        record2.action_commit(payload2['mapping'], self.company)
        self.assertEqual(self.env['vuma.route'].search_count([
            ('name', '=', 'Route 12 - CBD')]), 1)
        three = self.env['res.partner'].search([('ref', '=', 'C103')], limit=1)
        self.assertEqual(three.vuma_route_id, route)

    def test_group_columns_land_in_region_not_route(self):
        headers = [
            'Number', 'Account Name', 'Contact Name', 'Group Name',
            'Telephone No', 'Total Balance', 'Credit Limit', 'Group',
            'Terms', 'Region',
        ]
        rows = [
            headers,
            ['G001', 'Region Winner', 'Ann', 'Retail Group A', '0111',
             'R10.00', 100, 'G1', 'COD', 'Harare North'],
            ['G002', 'Group Name Fallback', 'Bob', 'Bulawayo', '0112',
             'R20.00', 200, 'G2', 'COD', ''],
            ['G003', 'Group Fallback', 'Cara', '', '0113',
             'R30.00', 300, 'Mutare', 'COD', ''],
        ]
        record, payload = self._upload(rows, 'customer_groups_region.xlsx')
        self.assertEqual(payload['schemaType'], 'debtor')
        mapping = payload['mapping']
        self.assertEqual(mapping['Group Name'], 'route_area')
        self.assertEqual(mapping['Group'], 'route_area')
        self.assertEqual(mapping['Region'], 'route_area')
        self.assertNotIn('route', mapping.values())
        # preview shows the upload company next to the mapped rows
        self.assertEqual(payload['preview']['columns'][-1]['label'], 'Company')
        self.assertEqual(payload['preview']['rows'][0][-1],
                         self.company.display_name)

        routes_before = self.env['vuma.route'].search_count([])
        stats = record.action_commit(mapping, self.company)
        self.assertEqual(stats['created'], 3)
        self.assertEqual(stats['errorCount'], 0)
        # No routes were created from the group / region columns.
        self.assertEqual(self.env['vuma.route'].search_count([]), routes_before)

        Partner = self.env['res.partner']
        one = Partner.search([('ref', '=', 'G001')], limit=1)
        two = Partner.search([('ref', '=', 'G002')], limit=1)
        three = Partner.search([('ref', '=', 'G003')], limit=1)
        self.assertEqual(one.vuma_area_id.name, 'Harare North')
        self.assertEqual(two.vuma_area_id.name, 'Bulawayo')
        self.assertEqual(three.vuma_area_id.name, 'Mutare')
        for partner in (one, two, three):
            self.assertFalse(partner.vuma_route_id)
            self.assertEqual(partner.vuma_company_id, self.company)
            self.assertEqual(partner.vuma_import_opening_balance >= 0, True)

    def test_commit_updates_and_renames_contact(self):
        record, payload = self._upload(debtor_rows())
        record.action_commit(payload['mapping'], self.company)

        rows = debtor_rows()
        rows[2] = list(rows[2])
        rows[2][2] = 'Janet Doe'          # Contact Name
        rows[2][5] = 'R99.00'             # Total Balance
        record2, payload2 = self._upload(rows, 'arch_debtors_v2.xlsx')
        stats = record2.action_commit(payload2['mapping'], self.company)
        self.assertEqual(stats['created'], 0)
        self.assertEqual(stats['updated'], 2)

        acme = self.env['res.partner'].search([('ref', '=', 'C001')],
                                               limit=1)
        self.assertEqual(acme.vuma_import_opening_balance, 99.0)
        contact = acme.child_ids.filtered(lambda c: c.type == 'contact')
        self.assertEqual(contact.name, 'Janet Doe')
        self.assertEqual(
            self.env['account.payment.term'].search_count(
                [('name', '=ilike', '30 Days')]),
            1)

    def test_ambiguous_name_without_code_reports_error(self):
        Partner = self.env['res.partner']
        Partner.create({'name': 'Twin Traders'})
        Partner.create({'name': 'Twin Traders'})
        record, payload = self._upload(
            [['Account Name', 'Telephone No'],
             ['Twin Traders', '0111']],
            'ambiguous.xlsx')
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 0)
        self.assertEqual(stats['errorCount'], 1)
        self.assertIn('Twin Traders', stats['errors'][0]['message'])

    def test_unknown_code_creates_rather_than_guesses(self):
        # an existing account with the same name must not swallow a row
        # that carries a different customer code
        self.env['res.partner'].create(
            {'name': 'Twin Traders', 'ref': 'C001'})
        record, payload = self._upload(
            [['Number', 'Account Name'],
             ['C999', 'Twin Traders']],
            'new_code.xlsx')
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(
            self.env['res.partner'].search_count(
                [('ref', '=', 'C999')]),
            1)


@tagged('post_install', '-at_install', MODULE)
class TestImportCreditors(TransactionCase):
    """Upload -> commit for creditor / supplier files."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.File = cls.env['vuma.import.file']
        cls.company = cls.env.company

    def _upload(self, rows, name='arch_creditors.xlsx'):
        return self.File.create_from_upload(name, make_xlsx(rows))

    def test_upload_detects_creditor_schema(self):
        _record, payload = self._upload(creditor_rows())
        self.assertEqual(payload['schemaType'], 'creditor')
        self.assertEqual(payload['mapping']['Supplier Code'], 'supplier_code')
        self.assertEqual(payload['mapping']['Credit Limit'],
                         'supplier_credit_limit')

    def test_commit_creates_creditors_with_company_reference(self):
        record, payload = self._upload(creditor_rows())
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['errorCount'], 0)
        Partner = self.env['res.partner']
        one = Partner.search([('ref', '=', 'S001')], limit=1)
        self.assertTrue(one)
        self.assertEqual(one.name, 'Supplier One (Pty) Ltd')
        self.assertEqual(one.supplier_rank, 1)
        self.assertEqual(one.vuma_company_id, self.company)
        self.assertEqual(one.vuma_import_opening_balance, 4200.0)
        self.assertEqual(one.vuma_supplier_credit_limit, 10000.0)
        self.assertEqual(one.property_supplier_payment_term_id.name, '30 Days')
        contact = one.child_ids.filtered(lambda c: c.type == 'contact')
        self.assertEqual(len(contact), 1)
        self.assertEqual(contact.name, 'Sarah Moyo')

        # Re-uploading the same supplier code updates instead of duplicating.
        rows = creditor_rows()
        rows[2] = list(rows[2])
        rows[2][1] = 'Supplier One Renamed'
        record2, payload2 = self._upload(rows, 'creditors_v2.xlsx')
        stats2 = record2.action_commit(payload2['mapping'], self.company)
        self.assertEqual(stats2['created'], 0)
        self.assertEqual(stats2['updated'], 2)
        self.assertEqual(one.name, 'Supplier One Renamed')

    def test_creditor_company_reference_follows_upload_company(self):
        other_company = self.env['res.company'].create({
            'name': 'Creditor Upload Company Test'})
        rows = [
            list(CREDITOR_HEADERS),
            ['S900', 'Other Company Supplier', '', '', '', '', '', ''],
        ]
        record, payload = self._upload(rows, 'creditors_company_two.xlsx')
        stats = record.action_commit(payload['mapping'], other_company)
        self.assertEqual(stats['created'], 1)
        supplier = self.env['res.partner'].search(
            [('ref', '=', 'S900')], limit=1)
        self.assertTrue(supplier)
        self.assertEqual(supplier.vuma_company_id, other_company)
        self.assertEqual(supplier.supplier_rank, 1)

    def test_arch_supplier_file_commit_and_company_column(self):
        currency = self.env.ref('base.USD')
        rows = [
            ['Arch Creditor List'],
            list(SUPPLIER_HEADERS),
            ['S100', 'Metro Wholesale Suppliers', 'Alice Moyo', 'Bob Ncube',
             'G1', 'Metro Group', 'Buying Group', '0115550000',
             '0115550001', 'USD', '1.250000', 'R12,345.67', 'A0001'],
        ]
        record, payload = self._upload(rows, 'arch_suppliers.xlsx')
        self.assertEqual(payload['schemaType'], 'creditor')
        self.assertTrue(payload['profile'])
        self.assertEqual(payload['profile']['name'], 'Arch Creditors')
        # The upload company is shown as the last preview column.
        self.assertEqual(payload['preview']['columns'][-1]['label'], 'Company')
        self.assertEqual(payload['preview']['rows'][0][-1],
                         self.company.display_name)
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['errorCount'], 0)

        supplier = self.env['res.partner'].search(
            [('ref', '=', 'S100')], limit=1)
        self.assertTrue(supplier)
        self.assertEqual(supplier.name, 'Metro Wholesale Suppliers')
        self.assertEqual(supplier.vuma_company_id, self.company)
        self.assertEqual(supplier.phone, '0115550000')
        self.assertEqual(supplier.fax, '0115550001')
        self.assertEqual(supplier.vuma_import_currency, 'USD')
        self.assertEqual(supplier.property_purchase_currency_id, currency)
        self.assertEqual(supplier.vuma_import_exchange_rate, 1.25)
        self.assertEqual(supplier.vuma_import_opening_balance, 12345.67)
        self.assertEqual(supplier.vuma_pcn_sort, 'A0001')
        self.assertEqual(supplier.vuma_supplier_type, 'buying_group')
        creditor_groups = supplier.vuma_creditor_group_ids
        self.assertEqual(len(creditor_groups), 1)
        self.assertEqual(creditor_groups.name, 'Metro Group')
        supplier_groups = supplier.vuma_supplier_group_ids
        self.assertEqual(len(supplier_groups), 1)
        self.assertEqual(supplier_groups.name, 'Metro Group')
        contacts = supplier.child_ids.filtered(
            lambda child: child.type == 'contact').sorted('id')
        self.assertEqual(contacts.mapped('name'), ['Alice Moyo', 'Bob Ncube'])
        self.assertEqual(contacts[0].vuma_company_id, self.company)

    def test_supplier_imports_fifteen_contacts_with_all_details(self):
        headers = ['Number', 'Account Name']
        for slot in range(1, 16):
            headers += [
                'Contact %d Name' % slot,
                'Contact %d Email' % slot,
                'Contact %d Phone' % slot,
                'Contact %d Work Number' % slot,
                'Contact %d Mobile' % slot,
                'Contact %d Fax' % slot,
                'Contact %d Job Title' % slot,
                'Contact %d Notes' % slot,
            ]
        row = ['S200', 'Fifteen Contact Suppliers']
        for slot in range(1, 16):
            row += [
                'Person %d' % slot,
                'person%d@example.com' % slot,
                '011%07d' % slot,
                '012%07d' % slot,
                '073%07d' % slot,
                '086%07d' % slot,
                'Buyer %d' % slot,
                'Notes for contact %d' % slot,
            ]
        record, payload = self._upload(
            [headers, row], 'supplier_15_contacts.xlsx')
        self.assertEqual(payload['schemaType'], 'creditor')
        for slot in range(1, 16):
            self.assertEqual(
                payload['mapping']['Contact %d Email' % slot],
                'contact_%d_email' % slot)
        stats = record.action_commit(payload['mapping'], self.company)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['errorCount'], 0)

        supplier = self.env['res.partner'].search(
            [('ref', '=', 'S200')], limit=1)
        contacts = supplier.child_ids.filtered(
            lambda child: child.type == 'contact').sorted('id')
        self.assertEqual(len(contacts), 15)
        for index, contact in enumerate(contacts, start=1):
            self.assertEqual(contact.name, 'Person %d' % index)
            self.assertEqual(contact.email, 'person%d@example.com' % index)
            self.assertEqual(contact.phone, '011%07d' % index)
            self.assertEqual(contact.work_number, '012%07d' % index)
            self.assertEqual(contact.mobile, '073%07d' % index)
            self.assertEqual(contact.fax, '086%07d' % index)
            self.assertEqual(contact.function, 'Buyer %d' % index)
            self.assertIn('Notes for contact %d' % index,
                          contact.comment or '')

        # Re-uploading the same file updates the contacts in place.
        record2, payload2 = self._upload(
            [headers, row], 'supplier_15_contacts_v2.xlsx')
        stats2 = record2.action_commit(payload2['mapping'], self.company)
        self.assertEqual(stats2['updated'], 1)
        self.assertEqual(len(supplier.child_ids.filtered(
            lambda child: child.type == 'contact')), 15)


@tagged('post_install', '-at_install', MODULE)
class TestImportHttp(HttpCase):
    """Smoke test: page renders, upload/commit flow works over HTTP."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env['res.users'].create({
            'name': 'Import Ops User',
            'login': 'vuma_import_ops_user',
            'password': 'vuma_import_ops_user',
            'group_ids': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('vuma_retail_ops.group_vuma_ops_manager').id,
            ])],
        })
        cls.outsider = cls.env['res.users'].create({
            'name': 'Import Outsider',
            'login': 'vuma_import_outsider',
            'password': 'vuma_import_outsider',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id])],
        })

    def test_page_upload_and_commit(self):
        self.authenticate(self.user.login, self.user.password)

        page = self.url_open('/vuma/import')
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b'Traceback', page.content)
        self.assertIn(b'vumaImport', page.content)
        self.assertIn(b'accept=".xls,.xlsx,.csv"', page.content)
        self.assertIn(b'viCompanySelect', page.content)
        self.assertIn(b'Upload to company', page.content)
        self.assertIn(b'data-schema="creditor"', page.content)

        response = self.url_open(
            '/vuma/import/upload',
            files={'file': ('arch_products.xlsx',
                            make_xlsx(product_rows()), XLSX_MIME)})
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertIn('fileId', payload)
        self.assertEqual(payload['schemaType'], 'product')
        self.assertEqual(payload['rowCount'], 2)

        schema = self.url_open(
            '/vuma/import/schema?schema_type=product').json()
        self.assertIn('barcode', [t['key'] for t in schema['targets']])

        profiles = self.url_open(
            '/vuma/import/profiles?schema_type=product').json()
        self.assertIn('Arch Products',
                      [p['name'] for p in profiles['profiles']])

        preview = self.url_open('/vuma/import/preview', json={
            'fileId': payload['fileId'],
            'columnMappings': payload['mapping'],
        })
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()['columns'])

        commit = self.url_open('/vuma/import/commit', json={
            'fileId': payload['fileId'],
            'companyId': self.user.company_id.id,
            'columnMappings': payload['mapping'],
        })
        self.assertEqual(commit.status_code, 200, commit.text)
        stats = commit.json()
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['errorCount'], 0)
        self.assertEqual(stats['companyId'], self.user.company_id.id)

        product = self.env['product.product'].search(
            [('barcode', '=', '001')])
        self.assertTrue(product)
        self.assertEqual(product.name, 'Cola 500ml')

        # saving the mapping as a profile works over HTTP too
        save = self.url_open('/vuma/import/profiles/save', json={
            'fileId': payload['fileId'],
            'name': 'HTTP Test Mapping',
            'sourceSystem': 'Arch',
            'schemaType': 'product',
            'columnMappings': payload['mapping'],
        })
        self.assertEqual(save.status_code, 200, save.text)
        self.assertEqual(save.json()['profile']['name'], 'HTTP Test Mapping')

    def test_upload_rejects_wrong_extension_over_http(self):
        self.authenticate(self.user.login, self.user.password)
        response = self.url_open(
            '/vuma/import/upload',
            files={'file': ('notes.txt', b'hello,world\n1,2\n',
                            'text/plain')})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn('spreadsheet', response.json()['error'])

    def test_page_hidden_from_users_without_the_group(self):
        self.authenticate(self.outsider.login, self.outsider.password)
        page = self.url_open('/vuma/import', allow_redirects=False)
        self.assertIn(page.status_code, (301, 302, 303))
        # a non-empty JSON body matters: url_open falls back to GET for
        # falsy payloads and the route only accepts POST
        upload = self.url_open('/vuma/import/upload', json={'note': 'none'},
                               allow_redirects=False)
        self.assertEqual(upload.status_code, 403)
