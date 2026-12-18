# -*- coding: utf-8 -*-
"""Target schema, default mapping rules, fuzzy auto-map and value cleaning.

Pure Python (no Odoo imports) so the mapping logic stays trivially
unit-testable and reusable from the model layer and the tests alike.
"""
import difflib
import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# --------------------------------------------------------------------------- #
# Normalisation / similarity
# --------------------------------------------------------------------------- #


def normalize(value):
    """Lower-case *value* and keep only letters, digits and single spaces.

    ``'Landed Cost Price (Excl)'`` -> ``'landed cost price excl'`` so headers
    from different exports can be compared regardless of case, punctuation
    or spacing.
    """
    if value is None:
        return ''
    text = str(value).lower().strip()
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def similarity(left, right):
    """difflib ratio between two normalised strings (0.0 - 1.0)."""
    if not left or not right:
        return 0.0
    return difflib.SequenceMatcher(None, left, right).ratio()


FUZZY_THRESHOLD = 0.75
PROFILE_COVERAGE = 0.6

# --------------------------------------------------------------------------- #
# Target schema — the columns we actually have in Odoo
# --------------------------------------------------------------------------- #

# Every target: key (stable id), label (shown in the UI), type (cleaner),
# group (dropdown grouping), optional required/key_field flags and an optional
# guard (field that must exist on the model before the target is offered).
SCHEMAS = {
    'product': [
        {'key': 'barcode', 'label': 'Barcode', 'type': 'string', 'group': 'Identity',
         'key_field': True,
         'help': 'Upsert key. Existing products are matched on Barcode, falling '
                 'back to SKU when the barcode cell is empty.'},
        {'key': 'sku', 'label': 'SKU (Internal Reference)', 'type': 'string',
         'group': 'Identity', 'key_field': True},
        {'key': 'product_name', 'label': 'Product Name', 'type': 'string',
         'group': 'Identity', 'required': True},
        {'key': 'parent_barcode', 'label': 'Base Product Code', 'type': 'string',
         'group': 'Identity'},
        {'key': 'cost_price_excl', 'label': 'Cost Price (Excl)', 'type': 'float',
         'group': 'Pricing',
         'help': 'Written to Cost (standard_price). Wins over Ave Cost when both '
                 'columns are mapped.'},
        {'key': 'avg_cost_excl', 'label': 'Ave Cost (Excl)', 'type': 'float',
         'group': 'Pricing',
         'help': 'Fallback for Cost Price (Excl): only applied when the landed '
                 'cost column has no value for the row.'},
        {'key': 'selling_price_incl', 'label': 'Selling Price (Incl)', 'type': 'float',
         'group': 'Pricing'},
        {'key': 'stock_quantity', 'label': 'Stock on Hand', 'type': 'float',
         'group': 'Stock',
         'help': 'Sets the absolute on-hand quantity with an inventory adjustment '
                 'in the current company warehouse.'},
        {'key': 'category', 'label': 'Product Category', 'type': 'string',
         'group': 'Categories',
         'help': 'Top level of the category chain (find-or-created).'},
        {'key': 'sub_category_1', 'label': 'Sub Category 1', 'type': 'string',
         'group': 'Categories'},
        {'key': 'sub_category_2', 'label': 'Sub Category 2', 'type': 'string',
         'group': 'Categories'},
        {'key': 'department', 'label': 'Stock Department', 'type': 'string',
         'group': 'Categories',
         'help': 'vuma.department (find-or-created). When left unmapped, new '
                 'products get the department named after their top category.'},
        {'key': 'till_item', 'label': 'Till Item (POS)', 'type': 'bool',
         'group': 'Flags', 'guard': 'available_in_pos'},
        {'key': 'stock_controlled', 'label': 'Stock Controlled', 'type': 'bool',
         'group': 'Flags'},
        {'key': 'discontinued', 'label': 'Discontinued', 'type': 'bool',
         'group': 'Flags',
         'help': 'Yes archives the product (variant and template).'},
        {'key': 'description_sale', 'label': 'Sales Description', 'type': 'text',
         'group': 'Details'},
        {'key': 'weight', 'label': 'Weight', 'type': 'float', 'group': 'Details'},
    ],
    'debtor': [
        {'key': 'customer_code', 'label': 'Customer Code', 'type': 'string',
         'group': 'Identity', 'key_field': True,
         'help': 'Upsert key (Reference). When unmapped, partners are matched '
                 'on an exact Business Name instead.'},
        {'key': 'business_name', 'label': 'Business Name', 'type': 'string',
         'group': 'Identity', 'required': True, 'key_field': True},
        {'key': 'contact_person', 'label': 'Contact Person', 'type': 'string',
         'group': 'Contact',
         'help': 'Stored as the company\u2019s contact partner (created or renamed).'},
        {'key': 'phone', 'label': 'Phone', 'type': 'string', 'group': 'Contact'},
        {'key': 'mobile', 'label': 'Mobile', 'type': 'string', 'group': 'Contact'},
        {'key': 'email', 'label': 'Email', 'type': 'string', 'group': 'Contact'},
        {'key': 'vat', 'label': 'VAT Number', 'type': 'string', 'group': 'Contact'},
        {'key': 'street', 'label': 'Street', 'type': 'string', 'group': 'Address'},
        {'key': 'city', 'label': 'City', 'type': 'string', 'group': 'Address'},
        {'key': 'zip', 'label': 'Postal Code', 'type': 'string', 'group': 'Address'},
        {'key': 'current_balance', 'label': 'Current Balance', 'type': 'float',
         'group': 'Financial',
         'help': 'Stored as a reference figure (Imported Balance). The live '
                 'balance is calculated by accounting and cannot be written.'},
        {'key': 'credit_limit', 'label': 'Credit Limit', 'type': 'float',
         'group': 'Financial'},
        {'key': 'payment_terms', 'label': 'Payment Terms', 'type': 'string',
         'group': 'Financial',
         'help': 'Payment term is found by name or created with immediate terms.'},
        {'key': 'notes', 'label': 'Notes', 'type': 'text', 'group': 'Details'},
    ],
}

TARGETS_BY_KEY = {
    schema: {target['key']: target for target in targets}
    for schema, targets in SCHEMAS.items()
}
SCHEMA_LABELS = {'product': 'Products', 'debtor': 'Debtors'}

# --------------------------------------------------------------------------- #
# Default rules: normalised source header -> target key (the Arch export)
# --------------------------------------------------------------------------- #

DEFAULT_RULES = {
    'product': {
        'product code': 'barcode',
        'barcode': 'barcode',
        'ean': 'barcode',
        'ean13': 'barcode',
        'upc': 'barcode',
        'gtin': 'barcode',
        'sku': 'sku',
        'item code': 'sku',
        'internal reference': 'sku',
        'description': 'product_name',
        'product name': 'product_name',
        'item name': 'product_name',
        'name': 'product_name',
        'base product code': 'parent_barcode',
        'parent barcode': 'parent_barcode',
        'landed cost price excl': 'cost_price_excl',
        'cost price excl': 'cost_price_excl',
        'cost price': 'cost_price_excl',
        'cost': 'cost_price_excl',
        'ave cost excl': 'avg_cost_excl',
        'average cost excl': 'avg_cost_excl',
        'ave cost': 'avg_cost_excl',
        'average cost': 'avg_cost_excl',
        'selling price incl': 'selling_price_incl',
        'selling price': 'selling_price_incl',
        'sell price': 'selling_price_incl',
        'retail price': 'selling_price_incl',
        'list price': 'selling_price_incl',
        'rrp': 'selling_price_incl',
        'stock on hand': 'stock_quantity',
        'qty on hand': 'stock_quantity',
        'quantity on hand': 'stock_quantity',
        'on hand': 'stock_quantity',
        'stock qty': 'stock_quantity',
        'department name': 'category',
        'department': 'category',
        'category': 'category',
        'product category': 'category',
        'level1 description': 'sub_category_1',
        'level 1 description': 'sub_category_1',
        'level1': 'sub_category_1',
        'level 1': 'sub_category_1',
        'level2 description': 'sub_category_2',
        'level 2 description': 'sub_category_2',
        'level2': 'sub_category_2',
        'level 2': 'sub_category_2',
        'till item': 'till_item',
        'stock contolled': 'stock_controlled',   # spelling used by the Arch export
        'stock controlled': 'stock_controlled',
        'manage stock': 'stock_controlled',
        'inventory tracked': 'stock_controlled',
        'discontinued': 'discontinued',
        'obsolete': 'discontinued',
        'archived': 'discontinued',
        'long description': 'description_sale',
        'sales description': 'description_sale',
        'online description': 'description_sale',
        'weight': 'weight',
        'gross weight': 'weight',
    },
    'debtor': {
        'number': 'customer_code',
        'account number': 'customer_code',
        'customer number': 'customer_code',
        'customer code': 'customer_code',
        'account code': 'customer_code',
        'debtor number': 'customer_code',
        'code': 'customer_code',
        'account name': 'business_name',
        'business name': 'business_name',
        'customer name': 'business_name',
        'debtor name': 'business_name',
        'name': 'business_name',
        'contact name': 'contact_person',
        'contact person': 'contact_person',
        'contact': 'contact_person',
        'attention': 'contact_person',
        'attn': 'contact_person',
        'telephone no': 'phone',
        'telephone': 'phone',
        'telephone number': 'phone',
        'phone': 'phone',
        'phone number': 'phone',
        'tel': 'phone',
        'tel no': 'phone',
        'mobile': 'mobile',
        'mobile no': 'mobile',
        'cell': 'mobile',
        'cellphone': 'mobile',
        'cell no': 'mobile',
        'email': 'email',
        'e mail': 'email',
        'email address': 'email',
        'vat': 'vat',
        'vat no': 'vat',
        'vat number': 'vat',
        'tax no': 'vat',
        'tax id': 'vat',
        'gst no': 'vat',
        'total balance': 'current_balance',
        'current balance': 'current_balance',
        'balance': 'current_balance',
        'opening balance': 'current_balance',
        'amount owing': 'current_balance',
        'credit limit': 'credit_limit',
        'terms': 'payment_terms',
        'payment terms': 'payment_terms',
        'payment term': 'payment_terms',
        'street': 'street',
        'address': 'street',
        'address line 1': 'street',
        'street address': 'street',
        'city': 'city',
        'town': 'city',
        'zip': 'zip',
        'postal code': 'zip',
        'postcode': 'zip',
        'notes': 'notes',
        'note': 'notes',
        'comments': 'notes',
        'comment': 'notes',
        'remarks': 'notes',
    },
}

# Anchors used to find the header row and to guess the data set.
PRODUCT_ANCHORS = frozenset(DEFAULT_RULES['product']) | {
    'barcode', 'ean', 'ean13', 'upc', 'gtin', 'sku', 'item code',
    'retail price', 'qty', 'stock', 'price incl',
}
DEBTOR_ANCHORS = frozenset(DEFAULT_RULES['debtor']) | {
    'debtor', 'account', 'telephone', 'customer', 'credit', 'balance',
}
ALL_ANCHORS = PRODUCT_ANCHORS | DEBTOR_ANCHORS

# --------------------------------------------------------------------------- #
# Value cleaning
# --------------------------------------------------------------------------- #

TRUE_TOKENS = {'1', 'true', 't', 'yes', 'y', 'x', 'on', '\u2713'}
FALSE_TOKENS = {'0', 'false', 'f', 'no', 'n', 'off'}

TYPE_WORDS = {'float': 'number', 'bool': 'yes/no value', 'string': 'text',
              'text': 'text'}


def is_empty(value):
    """True when the cell carries no information at all."""
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def clean_string(value):
    """Codes / names kept as text: no int(), no scientific notation, no lost
    leading zeros."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value == int(value):
            return str(int(value))
        return repr(value)
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(value, date):
        return value.strftime('%Y-%m-%d')
    text = str(value).strip()
    if not text:
        return None
    # Excel often stores barcodes as '6.3E+11' strings — expand them fully.
    if re.fullmatch(r'-?\d+(\.\d+)?[eE][+-]?\d+', text):
        try:
            number = Decimal(text)
            if number == number.to_integral_value():
                return str(int(number))
            return format(number.normalize(), 'f')
        except (InvalidOperation, ValueError, OverflowError):
            pass
    # '123.0' style strings produced by spreadsheet exports.
    if re.fullmatch(r'-?\d+\.0+', text):
        return text.split('.')[0]
    return text


def clean_float(value):
    """Amounts: strip currency symbols and thousands separators, honour
    parentheses as negatives."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip()
    if not text:
        return None
    negative = False
    if text.startswith('(') and text.endswith(')'):
        negative = True
        text = text[1:-1].strip()
    text = re.sub(r'[R$€£\s\u00a0]', '', text)
    if not text:
        return None
    if ',' in text and '.' in text:
        # The right-most separator is the decimal one.
        if text.rfind(',') > text.rfind('.'):
            text = text.replace('.', '').replace(',', '.')
        else:
            text = text.replace(',', '')
    elif ',' in text:
        if re.fullmatch(r'-?\d{1,3}(,\d{3})+', text):
            text = text.replace(',', '')      # 1,234 -> 1234
        else:
            text = text.replace(',', '.')     # 12,5  -> 12.5
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return -number if negative else number


def clean_bool(value):
    """Booleans: 1/0, true/false, yes/no, y/n, t/f, x, on/off, check mark."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        if value == 1:
            return True
        if value == 0:
            return False
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text in TRUE_TOKENS:
        return True
    if text in FALSE_TOKENS:
        return False
    return None


CLEANERS = {
    'string': clean_string,
    'text': clean_string,
    'float': clean_float,
    'bool': clean_bool,
}


def clean_value(field_type, value):
    return CLEANERS.get(field_type, clean_string)(value)


def detect_schema(headers):
    """Guess 'product' or 'debtor' from how many anchors each side has."""
    product_hits = 0
    debtor_hits = 0
    for header in headers:
        norm = normalize(header)
        if norm in PRODUCT_ANCHORS:
            product_hits += 1
        if norm in DEBTOR_ANCHORS:
            debtor_hits += 1
    return 'debtor' if debtor_hits > product_hits else 'product'


# --------------------------------------------------------------------------- #
# Auto-map
# --------------------------------------------------------------------------- #


def auto_map(headers, schema_type, profile=None, target_keys=None):
    """Suggest ``{source_header: target_key}`` plus per-column confidence.

    *profile* (optional dict with ``lines`` [(source, target)] and
    ``signature`` [normalised headers]) is a saved mapping and wins over
    everything: columns in its signature but without a line are explicitly
    ignored, columns it has never seen fall through to the built-in rules.
    """
    targets = [
        target for target in SCHEMAS.get(schema_type, SCHEMAS['product'])
        if target_keys is None or target['key'] in target_keys
    ]
    target_keys_available = {target['key'] for target in targets}
    label_norm = {target['key']: normalize(target['label']) for target in targets}
    rules = DEFAULT_RULES.get(schema_type, {})

    mapping = {}
    confidences = {}
    taken = set()

    def assign(header, target, via, score=None):
        mapping[header] = target
        confidences[header] = {'via': via, 'target': target, 'score': score}
        taken.add(target)

    # 1) saved profile ---------------------------------------------------
    profile_lines = {}
    profile_signature = set()
    if profile:
        profile_lines = {
            normalize(source): target
            for source, target in (profile.get('lines') or [])
        }
        profile_signature = set(profile.get('signature') or [])
    for header in headers:
        if not profile:
            break
        norm = normalize(header)
        if norm in profile_lines:
            target = profile_lines[norm]
            if target in target_keys_available and target not in taken:
                assign(header, target, 'profile', 1.0)
            else:
                confidences[header] = {'via': 'none', 'target': None}
            continue
        if norm in profile_signature:
            confidences[header] = {'via': 'ignored', 'target': None}

    # 2) exact default rules ---------------------------------------------
    for header in headers:
        if header in mapping or header in confidences:
            continue
        target = rules.get(normalize(header))
        if target and target in target_keys_available and target not in taken:
            assign(header, target, 'rule', 1.0)

    # 3) exact label match ------------------------------------------------
    for header in headers:
        if header in mapping or header in confidences:
            continue
        norm = normalize(header)
        for target in targets:
            if target['key'] in taken:
                continue
            if norm and norm == label_norm[target['key']]:
                assign(header, target['key'], 'exact', 1.0)
                break

    # 4) fuzzy pass (greedy, best score first) ----------------------------
    phrases = [(label_norm[target['key']], target['key']) for target in targets]
    phrases += [
        (source, target) for source, target in rules.items()
        if target in target_keys_available
    ]
    candidates = []
    for header in headers:
        if header in mapping or header in confidences:
            continue
        norm = normalize(header)
        if len(norm) < 3:
            continue
        for phrase, target in phrases:
            if target in taken:
                continue
            score = similarity(norm, phrase)
            if score >= FUZZY_THRESHOLD:
                candidates.append((score, header, target))
    candidates.sort(key=lambda item: -item[0])   # stable: header order on ties
    for score, header, target in candidates:
        if header in mapping or target in taken:
            continue
        assign(header, target, 'fuzzy', round(score, 2))

    # 5) everything else is explicitly unmapped ---------------------------
    for header in headers:
        if header not in mapping and header not in confidences:
            confidences[header] = {'via': 'none', 'target': None}

    return mapping, confidences


def match_profile(headers, profiles):
    """Pick the saved mapping that covers the upload best.

    *profiles* is a list of dicts with ``id``, ``signature`` (normalised
    headers) and ``last_used`` (epoch seconds or 0).  A profile matches when
    at least ``PROFILE_COVERAGE`` of its own columns exist in the upload;
    ties go to the most recently used mapping.
    """
    normalised = {normalize(header) for header in headers}
    best = None
    best_key = None
    for profile in profiles:
        signature = set(profile.get('signature') or [])
        if not signature:
            continue
        matched = signature & normalised
        if not matched:
            continue
        coverage = len(matched) / float(len(signature))
        if coverage < PROFILE_COVERAGE:
            continue
        key = (coverage, profile.get('last_used') or 0.0, profile.get('id') or 0)
        if best_key is None or key > best_key:
            best = profile
            best_key = key
    return best


# --------------------------------------------------------------------------- #
# Preview
# --------------------------------------------------------------------------- #


def build_preview(schema_type, headers, rows, mapping):
    """Transform *rows* under *mapping* for the 5-row live preview.

    Returns ``{'columns': [{key, label, source}], 'rows': [[value, ...]]}``
    with one column per mapped target, in schema order.
    """
    targets = [
        target for target in SCHEMAS.get(schema_type, SCHEMAS['product'])
        if target['key'] in set(mapping.values())
    ]
    source_by_target = {}
    for source, target in mapping.items():
        if target and target not in source_by_target:
            source_by_target[target] = source
    columns = [
        {'key': target['key'], 'label': target['label'],
         'source': source_by_target.get(target['key'], '')}
        for target in targets
    ]
    definitions = TARGETS_BY_KEY.get(schema_type, {})
    out_rows = []
    for row in rows:
        values = {}
        for index, header in enumerate(headers):
            target = mapping.get(header)
            if not target or target in values:
                continue
            definition = definitions.get(target)
            raw = row[index] if index < len(row) else None
            values[target] = clean_value(
                definition['type'] if definition else 'string', raw)
        out_rows.append([values.get(target['key']) for target in targets])
    return {'columns': columns, 'rows': out_rows}
