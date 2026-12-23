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

# Up to 15 contacts per supplier file.  Slot 1 reuses the existing
# ``contact_person`` target; the remaining slots get ``contact_N_name`` and
# every slot gets detail targets (email, phone, work number, mobile, fax,
# job title and notes).
MAX_CONTACTS = 15
CONTACT_DETAIL_FIELDS = (
    ('email', 'Email', 'string'),
    ('phone', 'Phone', 'string'),
    ('work_number', 'Work Number', 'string'),
    ('mobile', 'Mobile', 'string'),
    ('fax', 'Fax', 'string'),
    ('position', 'Job Title', 'string'),
    ('notes', 'Notes', 'text'),
)


def _contact_targets():
    """Target definitions for contact slots 1..MAX_CONTACTS."""
    targets = []
    for slot in range(1, MAX_CONTACTS + 1):
        if slot > 1:
            targets.append({
                'key': 'contact_%d_name' % slot,
                'label': 'Contact %d Name' % slot,
                'type': 'string', 'group': 'Contacts',
                'help': 'Supplier contact %d, stored as a child contact '
                        'partner.' % slot,
            })
        for suffix, label, field_type in CONTACT_DETAIL_FIELDS:
            targets.append({
                'key': 'contact_%d_%s' % (slot, suffix),
                'label': 'Contact %d %s' % (slot, label),
                'type': field_type, 'group': 'Contacts',
                'help': 'Contact %d %s, stored on the child contact '
                        'partner.' % (slot, label),
            })
    return targets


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
        {'key': 'customer_code', 'label': 'Debtor / Account Number', 'type': 'string',
         'group': 'Identity', 'key_field': True,
         'help': 'Upsert key (Reference). Also used to quick-search the '
                 'customer by account/debtor number. When unmapped, partners '
                 'are matched on an exact Business Name instead.'},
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
        {'key': 'route_area', 'label': 'Region / Area / Zone', 'type': 'string',
         'group': 'Route & Area',
         'help': 'Customer region / route area (find-or-created). '
                 'Region, Area, Zone, Group Name and Group from the file '
                 'fall back in that order; area groups live here, not in '
                 'Route or Customer Groups.'},
        {'key': 'route', 'label': 'Route', 'type': 'string',
         'group': 'Route & Area',
         'help': 'Customer route (find-or-created inside the area). The route '
                 'carries the team and default salesperson.'},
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
    'creditor': [
        {'key': 'supplier_code', 'label': 'Creditor / Supplier Code', 'type': 'string',
         'group': 'Identity', 'key_field': True,
         'help': 'Upsert key (Reference). When unmapped, suppliers are matched '
                 'on an exact Business Name instead.'},
        {'key': 'business_name', 'label': 'Business Name', 'type': 'string',
         'group': 'Identity', 'required': True, 'key_field': True},
        {'key': 'contact_person', 'label': 'Contact Person', 'type': 'string',
         'group': 'Contact',
         'help': 'Stored as the supplier\u2019s primary child contact '
                 'partner (Contact 1). Additional contacts use the Contact '
                 '2..%d targets.' % MAX_CONTACTS},
        {'key': 'phone', 'label': 'Phone', 'type': 'string', 'group': 'Contact'},
        {'key': 'mobile', 'label': 'Mobile', 'type': 'string', 'group': 'Contact'},
        {'key': 'fax', 'label': 'Fax', 'type': 'string', 'group': 'Contact'},
        {'key': 'email', 'label': 'Email', 'type': 'string', 'group': 'Contact'},
        {'key': 'vat', 'label': 'VAT Number', 'type': 'string', 'group': 'Contact'},
        {'key': 'creditor_group', 'label': 'Supplier Group', 'type': 'string',
         'group': 'Classification',
         'help': 'Supplier group (find-or-created in Supplier Groups). '
                 'Group Name wins over Group when both columns exist.'},
        {'key': 'supplier_type', 'label': 'Supplier Type', 'type': 'string',
         'group': 'Classification',
         'help': 'Direct Supplier or Buying Group. Values such as Direct, '
                 'Supplier, Buying Group or Group are accepted.'},
        {'key': 'street', 'label': 'Street', 'type': 'string', 'group': 'Address'},
        {'key': 'city', 'label': 'City', 'type': 'string', 'group': 'Address'},
        {'key': 'zip', 'label': 'Postal Code', 'type': 'string', 'group': 'Address'},
        {'key': 'current_balance', 'label': 'Current Balance', 'type': 'float',
         'group': 'Financial',
         'help': 'Stored as a reference figure (Imported Balance). The live '
                 'balance is calculated by accounting and cannot be written.'},
        {'key': 'supplier_credit_limit', 'label': 'Credit Limit With Supplier',
         'type': 'float', 'group': 'Financial',
         'help': 'The credit limit the supplier extends to us.'},
        {'key': 'currency', 'label': 'Currency', 'type': 'string',
         'group': 'Financial',
         'help': 'Sets the company-dependent Supplier Currency '
                 '(property_purchase_currency_id) when the currency exists; '
                 'the raw code is kept as Imported Currency.'},
        {'key': 'exchange_rate', 'label': 'Exchange Rate', 'type': 'float',
         'group': 'Financial',
         'help': 'Reference exchange rate reported by the source system. '
                 'Does not change accounting currency rates.'},
        {'key': 'payment_terms', 'label': 'Payment Terms', 'type': 'string',
         'group': 'Financial',
         'help': 'Supplier payment term found by name or created with immediate terms.'},
        {'key': 'notes', 'label': 'Notes', 'type': 'text', 'group': 'Details'},
        {'key': 'pcn_sort', 'label': 'PCN Sort', 'type': 'string',
         'group': 'Details',
         'help': 'PCN sort value from the source export, kept for reference.'},
    ],
}

# Supplier contact slots 1..15 (Contact 1 reuses ``contact_person``).
SCHEMAS['creditor'].extend(_contact_targets())

TARGETS_BY_KEY = {
    schema: {target['key']: target for target in targets}
    for schema, targets in SCHEMAS.items()
}
SCHEMA_LABELS = {'product': 'Products', 'debtor': 'Debtors', 'creditor': 'Creditors'}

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
        'debtor no': 'customer_code',
        'account no': 'customer_code',
        'acc number': 'customer_code',
        'acc no': 'customer_code',
        'code': 'customer_code',
        'area': 'route_area',
        'area name': 'route_area',
        'zone': 'route_area',
        'region': 'route_area',
        'territory': 'route_area',
        'route area': 'route_area',
        'group name': 'route_area',
        'group': 'route_area',
        'route': 'route',
        'route name': 'route',
        'sales route': 'route',
        'delivery route': 'route',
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
    'creditor': {
        'number': 'supplier_code',
        'supplier number': 'supplier_code',
        'supplier no': 'supplier_code',
        'supplier code': 'supplier_code',
        'creditor number': 'supplier_code',
        'creditor no': 'supplier_code',
        'creditor code': 'supplier_code',
        'vendor number': 'supplier_code',
        'vendor code': 'supplier_code',
        'account number': 'supplier_code',
        'account no': 'supplier_code',
        'account code': 'supplier_code',
        'code': 'supplier_code',
        'supplier name': 'business_name',
        'supplier': 'business_name',
        'creditor name': 'business_name',
        'creditor': 'business_name',
        'vendor name': 'business_name',
        'account name': 'business_name',
        'business name': 'business_name',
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
        'fax': 'fax',
        'fax no': 'fax',
        'fax number': 'fax',
        'facsimile': 'fax',
        'fax no.': 'fax',
        'work number': 'work_number',
        'work no': 'work_number',
        'work phone': 'work_number',
        'office number': 'work_number',
        'office phone': 'work_number',
        'currency': 'currency',
        'currency code': 'currency',
        'curr': 'currency',
        'exchange rate': 'exchange_rate',
        'exchange rate used': 'exchange_rate',
        'exch rate': 'exchange_rate',
        'group': 'creditor_group',
        'group name': 'creditor_group',
        'creditor group': 'creditor_group',
        'creditor group name': 'creditor_group',
        'supplier group': 'creditor_group',
        'supplier group name': 'creditor_group',
        'type': 'supplier_type',
        'supplier type': 'supplier_type',
        'creditor type': 'supplier_type',
        'vendor type': 'supplier_type',
        'pcn sort': 'pcn_sort',
        'pcnsort': 'pcn_sort',
        'pcn sorting': 'pcn_sort',
        'pcn sort code': 'pcn_sort',
        'total balance': 'current_balance',
        'current balance': 'current_balance',
        'balance': 'current_balance',
        'opening balance': 'current_balance',
        'amount owing': 'current_balance',
        'credit limit': 'supplier_credit_limit',
        'supplier credit limit': 'supplier_credit_limit',
        'credit limit with supplier': 'supplier_credit_limit',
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


def _creditor_contact_rules():
    """Default rules for Contact1..Contact15 and their detail columns.

    Slot 1 reuses ``contact_person`` so the existing single-contact files
    keep working; slots 2..15 map to ``contact_N_name``.  Every slot gets
    email, phone, work number, mobile, fax, job title and notes targets.
    """
    rules = {}
    detail_aliases = {
        'email': ('email', 'e mail', 'email address', 'mail'),
        'phone': ('phone', 'phone number', 'telephone', 'telephone no',
                  'telephone number', 'tel', 'tel no', 'contact number'),
        'work_number': ('work number', 'work no', 'work phone',
                        'work telephone', 'work tel', 'office number',
                        'office phone'),
        'mobile': ('mobile', 'mobile no', 'mobile number', 'cell',
                   'cell no', 'cellphone', 'cell phone', 'cell number'),
        'fax': ('fax', 'fax no', 'fax number'),
        'position': ('position', 'job title', 'title', 'designation',
                     'role'),
        'notes': ('notes', 'note', 'comments', 'comment', 'remarks'),
    }
    for slot in range(1, MAX_CONTACTS + 1):
        name_target = 'contact_person' if slot == 1 \
            else 'contact_%d_name' % slot
        prefixes = ['contact%d' % slot, 'contact %d' % slot]
        for prefix in prefixes:
            rules[prefix] = name_target
            rules[prefix + ' name'] = name_target
            rules[prefix + ' person'] = name_target
        for suffix, aliases in detail_aliases.items():
            target = 'contact_%d_%s' % (slot, suffix)
            for alias in aliases:
                for prefix in prefixes:
                    rules['%s %s' % (prefix, alias)] = target
                compact = alias.replace(' ', '')
                rules['%s%d' % (compact, slot)] = target
                rules['%s %d' % (compact, slot)] = target
    return rules


DEFAULT_RULES['creditor'].update(_creditor_contact_rules())

# Targets that may receive several source columns. Value resolution follows
# SOURCE_PRIORITY (earlier header wins), so a file carrying Region, Group Name
# and Group keeps Region when present and falls back to the group column only
# when the higher-priority column is blank.  Creditor Group follows the same
# fallback with Group Name taking precedence over Group.
MULTI_SOURCE_TARGETS = frozenset({'route_area', 'creditor_group'})
SOURCE_PRIORITY = {
    'route_area': (
        'region', 'area', 'area name', 'zone', 'territory', 'route area',
        'group name', 'group',
    ),
    'creditor_group': (
        'group name', 'supplier group name', 'creditor group name',
        'creditor group', 'supplier group', 'group',
    ),
}


def source_priority(target_key, header):
    order = SOURCE_PRIORITY.get(target_key)
    if not order:
        return 0
    norm = normalize(header)
    try:
        return order.index(norm)
    except ValueError:
        return len(order)


def ordered_sources(headers, mapping):
    """Return ``{target: [(priority, index, header), ...]}`` sorted by priority.

    Most targets have one source column; region/area accepts Region, Group Name
    and Group so the highest-priority non-empty cell can be used.
    """
    by_target = {}
    for index, header in enumerate(headers):
        target = mapping.get(header)
        if not target:
            continue
        by_target.setdefault(target, []).append(
            (source_priority(target, header), index, header))
    for target in by_target:
        by_target[target].sort()
    return by_target


# Anchors used to find the header row and to guess the data set.
PRODUCT_ANCHORS = frozenset(DEFAULT_RULES['product']) | {
    'barcode', 'ean', 'ean13', 'upc', 'gtin', 'sku', 'item code',
    'retail price', 'qty', 'stock', 'price incl',
}
DEBTOR_ANCHORS = frozenset(DEFAULT_RULES['debtor']) | {
    'debtor', 'account', 'telephone', 'customer', 'credit', 'balance',
}
CREDITOR_ANCHORS = frozenset(DEFAULT_RULES['creditor']) | {
    'creditor', 'supplier', 'vendor', 'account', 'telephone', 'credit', 'balance',
}
ALL_ANCHORS = PRODUCT_ANCHORS | DEBTOR_ANCHORS | CREDITOR_ANCHORS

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
    """Guess 'product', 'debtor' or 'creditor' from the column names.

    Debtor and creditor exports share many generic columns, so an explicit
    supplier/creditor/vendor word carries extra weight.
    """
    product_hits = 0
    debtor_hits = 0
    creditor_hits = 0
    for header in headers:
        norm = normalize(header)
        if norm in PRODUCT_ANCHORS:
            product_hits += 1
        if norm in DEBTOR_ANCHORS:
            debtor_hits += 1
        if norm in CREDITOR_ANCHORS:
            creditor_hits += 1
        if any(word in norm for word in ('supplier', 'creditor', 'vendor')):
            creditor_hits += 3
        if any(word in norm for word in ('debtor', 'customer')):
            debtor_hits += 3
    if creditor_hits > debtor_hits and creditor_hits > product_hits:
        return 'creditor'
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

    def allowed(target):
        return target in target_keys_available and (
            target in MULTI_SOURCE_TARGETS or target not in taken)

    def assign(header, target, via, score=None):
        mapping[header] = target
        confidences[header] = {'via': via, 'target': target, 'score': score}
        if target not in MULTI_SOURCE_TARGETS:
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
            if allowed(target):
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
        if target and allowed(target):
            assign(header, target, 'rule', 1.0)

    # 3) exact label match ------------------------------------------------
    for header in headers:
        if header in mapping or header in confidences:
            continue
        norm = normalize(header)
        for target in targets:
            if not allowed(target['key']):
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
            if not allowed(target):
                continue
            score = similarity(norm, phrase)
            if score >= FUZZY_THRESHOLD:
                candidates.append((score, header, target))
    candidates.sort(key=lambda item: -item[0])   # stable: header order on ties
    for score, header, target in candidates:
        if header in mapping or not allowed(target):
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
    by_target = ordered_sources(headers, mapping)
    source_by_target = {
        target: ' / '.join(header for _prio, _index, header in entries)
        for target, entries in by_target.items()
    }
    columns = [
        {'key': target['key'], 'label': target['label'],
         'source': source_by_target.get(target['key'], '')}
        for target in targets
    ]
    definitions = TARGETS_BY_KEY.get(schema_type, {})
    out_rows = []
    for row in rows:
        values = {}
        for target, entries in by_target.items():
            definition = definitions.get(target)
            if not definition:
                continue
            for _prio, index, _header in entries:
                raw = row[index] if index < len(row) else None
                cleaned = clean_value(definition['type'], raw)
                if cleaned is not None:
                    values[target] = cleaned
                    break
        out_rows.append([values.get(target['key']) for target in targets])
    return {'columns': columns, 'rows': out_rows}
