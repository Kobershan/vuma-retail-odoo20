# -*- coding: utf-8 -*-
"""User-defined classifications for stock, debtors and creditors.

Stock uses Odoo's standard product categories plus Vuma departments and the
new Vuma stock groups.  Debtors and creditors use Vuma partner classifications
(categories and departments for both, and groups for creditors alongside the
existing ``vuma.customer.group`` for customers).

Every classification exposes the same small board API used by the backend
drag-and-drop board: ``vuma_board_snapshot``, ``vuma_board_assign`` and
``vuma_board_quick_create``.  All assignment methods accept a list of item ids
so several cards can be dragged into a column in one action.
"""
from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


# Forward fields on res.partner, keyed by (scope, kind).
PARTNER_CLASSIFICATION_FIELDS = {
    ('debtor', 'category'): 'vuma_debtor_category_ids',
    ('debtor', 'department'): 'vuma_debtor_department_ids',
    ('creditor', 'category'): 'vuma_creditor_category_ids',
    ('creditor', 'department'): 'vuma_creditor_department_ids',
    ('creditor', 'group'): 'vuma_creditor_group_ids',
}

# Reverse fields on vuma.partner.classification, keyed the same way.
PARTNER_CLASSIFICATION_REVERSE_FIELDS = {
    ('debtor', 'category'): 'debtor_category_partner_ids',
    ('debtor', 'department'): 'debtor_department_partner_ids',
    ('creditor', 'category'): 'creditor_category_partner_ids',
    ('creditor', 'department'): 'creditor_department_partner_ids',
    ('creditor', 'group'): 'creditor_group_partner_ids',
}

PARTNER_SCOPE_LABELS = {'debtor': _('Debtor'), 'creditor': _('Creditor')}
PARTNER_KIND_LABELS = {
    'category': _('Category'),
    'department': _('Department'),
    'group': _('Group'),
}


def _vuma_board_limit(limit):
    try:
        return max(25, min(int(limit or 500), 2000))
    except (TypeError, ValueError):
        return 500


def _vuma_partner_axis(scope, kind):
    key = (scope, kind)
    if key not in PARTNER_CLASSIFICATION_FIELDS:
        raise ValidationError(_('Unknown partner classification type.'))
    return PARTNER_CLASSIFICATION_FIELDS[key], PARTNER_CLASSIFICATION_REVERSE_FIELDS[key]


def _vuma_partner_meta(partner, scope):
    """Short secondary line shown on a partner board card."""
    parts = []
    if partner.city:
        parts.append(partner.city)
    if scope == 'debtor':
        area = partner.vuma_area_id.name or (
            partner.vuma_route_id.area_id.name if partner.vuma_route_id else '')
        if area:
            parts.append(area)
        if partner.vuma_route_id:
            parts.append(partner.vuma_route_id.name)
    elif partner.vuma_supplier_type == 'buying_group' \
            and partner.vuma_buying_group_name:
        parts.append(partner.vuma_buying_group_name)
    if partner.vuma_company_id:
        parts.append(partner.vuma_company_id.name)
    return ' · '.join(parts)


class VumaPartnerClassification(models.Model):
    _name = 'vuma.partner.classification'
    _description = 'Partner Category, Department or Group'
    _order = 'scope, kind, sequence, name, id'

    name = fields.Char(string='Name', required=True)
    code = fields.Char(string='Code', index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)
    scope = fields.Selection(
        [('debtor', 'Debtor'), ('creditor', 'Creditor')],
        string='Applies To', required=True, default='debtor', index=True)
    kind = fields.Selection(
        [('category', 'Category'), ('department', 'Department'),
         ('group', 'Group')],
        string='Classification Type', required=True, default='category',
        index=True)
    description = fields.Text(string='Description')
    partner_count = fields.Integer(
        string='Items', compute='_compute_partner_count')
    debtor_category_partner_ids = fields.Many2many(
        'res.partner', 'vuma_partner_dcat_rel', 'classification_id',
        'partner_id', string='Debtor Category Customers')
    debtor_department_partner_ids = fields.Many2many(
        'res.partner', 'vuma_partner_ddept_rel', 'classification_id',
        'partner_id', string='Debtor Department Customers')
    creditor_category_partner_ids = fields.Many2many(
        'res.partner', 'vuma_partner_ccat_rel', 'classification_id',
        'partner_id', string='Creditor Category Suppliers')
    creditor_department_partner_ids = fields.Many2many(
        'res.partner', 'vuma_partner_cdept_rel', 'classification_id',
        'partner_id', string='Creditor Department Suppliers')
    creditor_group_partner_ids = fields.Many2many(
        'res.partner', 'vuma_partner_cgroup_rel', 'classification_id',
        'partner_id', string='Creditor Group Suppliers')

    @api.depends('scope', 'kind', 'debtor_category_partner_ids',
                 'debtor_department_partner_ids',
                 'creditor_category_partner_ids',
                 'creditor_department_partner_ids',
                 'creditor_group_partner_ids')
    def _compute_partner_count(self):
        for record in self:
            reverse_field = PARTNER_CLASSIFICATION_REVERSE_FIELDS.get(
                (record.scope, record.kind))
            record.partner_count = (
                len(record[reverse_field]) if reverse_field else 0)

    @api.model
    def _vuma_board_card(self, partner, scope, group_names_by_id, field_name):
        group_ids = [
            gid for gid in partner[field_name].ids
            if gid in group_names_by_id
        ]
        return {
            'id': partner.id,
            'name': partner.name or '',
            'ref': partner.ref or '',
            'email': partner.email or '',
            'phone': partner.phone or '',
            'city': partner.city or '',
            'area': partner.vuma_area_id.name or '',
            'route': partner.vuma_route_id.name or '',
            'company': partner.vuma_company_id.name or '',
            'meta': _vuma_partner_meta(partner, scope),
            'group_ids': group_ids,
            'group_names': [group_names_by_id[gid] for gid in group_ids],
        }

    @api.model
    def vuma_board_snapshot(self, search=None, limit=500, scope=None, kind=None):
        self.check_access('read')
        field_name, _reverse = _vuma_partner_axis(scope, kind)
        search = (search or '').strip()
        limit = _vuma_board_limit(limit)
        groups = self.search([
            ('scope', '=', scope),
            ('kind', '=', kind),
        ], order='sequence, name, id')
        group_names_by_id = {group.id: group.name for group in groups}
        Partner = self.env['res.partner'].sudo()
        domain = [
            ('active', '=', True),
            ('parent_id', '=', False),
        ]
        if scope == 'debtor':
            domain.append(('customer_rank', '>', 0))
        else:
            domain.append(('supplier_rank', '>', 0))
        if search:
            domain += [
                '|', '|', '|', '|', '|',
                ('name', 'ilike', search),
                ('ref', 'ilike', search),
                ('email', 'ilike', search),
                ('phone', 'ilike', search),
                ('city', 'ilike', search),
                ('street', 'ilike', search),
            ]
        total_count = Partner.search_count(domain)
        partners = Partner.search(domain, order='name, id', limit=limit)
        group_cards = {group.id: [] for group in groups}
        ungrouped = []
        for partner in partners:
            card = self._vuma_board_card(
                partner, scope, group_names_by_id, field_name)
            if not card['group_ids']:
                ungrouped.append(card)
            for group_id in card['group_ids']:
                group_cards[group_id].append(card)
        return {
            'groups': [{
                'id': group.id,
                'name': group.name,
                'code': group.code or '',
                'description': group.description or '',
                'meta': '',
                'count': len(group_cards[group.id]),
                'items': group_cards[group.id],
            } for group in groups],
            'ungrouped': ungrouped,
            'total_items': total_count,
            'shown_items': len(partners),
            'truncated': total_count > len(partners),
            'limit': limit,
            'search': search,
        }

    @api.model
    def vuma_board_assign(self, item_ids, target_group_id=None,
                          source_group_id=None, scope=None, kind=None):
        self.check_access('write')
        field_name, _reverse = _vuma_partner_axis(scope, kind)
        ids = []
        for item in item_ids or []:
            try:
                ids.append(int(item))
            except (TypeError, ValueError):
                continue
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise ValidationError(_('Select at least one record to allocate.'))
        Partner = self.env['res.partner']
        partners = Partner.browse(ids).exists()
        if not partners:
            raise ValidationError(_('The selected records were not found.'))
        wrong = partners.filtered(
            lambda partner: (
                partner.customer_rank <= 0 if scope == 'debtor'
                else partner.supplier_rank <= 0))
        if wrong:
            raise ValidationError(_(
                'Only %(scope)s accounts can be assigned here: %(names)s',
                scope=PARTNER_SCOPE_LABELS.get(scope, scope),
                names=', '.join(wrong.mapped('display_name'))))

        target = None
        if target_group_id:
            target = self.browse(int(target_group_id)).exists()
            if not target or target.scope != scope or target.kind != kind:
                raise ValidationError(_(
                    'The target %(kind)s does not belong to this board.',
                    kind=PARTNER_KIND_LABELS.get(kind, kind)))
        source = None
        if source_group_id:
            source = self.browse(int(source_group_id)).exists()
            if source and (source.scope != scope or source.kind != kind):
                raise ValidationError(_(
                    'The source %(kind)s does not belong to this board.',
                    kind=PARTNER_KIND_LABELS.get(kind, kind)))

        item_label = _('customer(s)') if scope == 'debtor' else _('creditor(s)')
        if target:
            commands = []
            if source and source != target:
                commands.append(Command.unlink(source.id))
            commands.append(Command.link(target.id))
            partners.write({field_name: commands})
            message = _(
                '%(count)s %(items)s allocated to %(target)s.',
                count=len(partners), items=item_label, target=target.name)
        else:
            partners.write({field_name: [Command.clear()]})
            message = _(
                '%(count)s %(items)s removed from all %(kind)ss.',
                count=len(partners), items=item_label,
                kind=PARTNER_KIND_LABELS.get(kind, kind).lower())
        return {'ok': True, 'updated': len(partners), 'message': message}

    @api.model
    def vuma_board_quick_create(self, name, scope=None, kind=None):
        self.check_access('create')
        _field_name, _reverse = _vuma_partner_axis(scope, kind)
        name = (name or '').strip()
        if not name:
            raise ValidationError(_('Enter a name first.'))
        existing = self.search([
            ('scope', '=', scope),
            ('kind', '=', kind),
            ('name', '=ilike', name),
        ], limit=1)
        if existing:
            return {
                'id': existing.id,
                'existing': True,
                'message': _('%(name)s already exists.', name=existing.name),
            }
        record = self.create({
            'name': name,
            'scope': scope,
            'kind': kind,
        })
        return {
            'id': record.id,
            'existing': False,
            'message': _(
                '%(kind)s %(name)s created.',
                kind=PARTNER_KIND_LABELS.get(kind, kind), name=record.name),
        }


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_debtor_category_ids = fields.Many2many(
        'vuma.partner.classification', 'vuma_partner_dcat_rel',
        'partner_id', 'classification_id', string='Customer Categories',
        domain=[('scope', '=', 'debtor'), ('kind', '=', 'category')])
    vuma_debtor_department_ids = fields.Many2many(
        'vuma.partner.classification', 'vuma_partner_ddept_rel',
        'partner_id', 'classification_id', string='Customer Departments',
        domain=[('scope', '=', 'debtor'), ('kind', '=', 'department')])
    vuma_creditor_category_ids = fields.Many2many(
        'vuma.partner.classification', 'vuma_partner_ccat_rel',
        'partner_id', 'classification_id', string='Creditor Categories',
        domain=[('scope', '=', 'creditor'), ('kind', '=', 'category')])
    vuma_creditor_department_ids = fields.Many2many(
        'vuma.partner.classification', 'vuma_partner_cdept_rel',
        'partner_id', 'classification_id', string='Creditor Departments',
        domain=[('scope', '=', 'creditor'), ('kind', '=', 'department')])
    vuma_creditor_group_ids = fields.Many2many(
        'vuma.partner.classification', 'vuma_partner_cgroup_rel',
        'partner_id', 'classification_id', string='Creditor Groups',
        domain=[('scope', '=', 'creditor'), ('kind', '=', 'group')])


class VumaStockGroup(models.Model):
    _name = 'vuma.stock.group'
    _description = 'Stock Group'
    _order = 'sequence, name, id'

    name = fields.Char(string='Group Name', required=True)
    code = fields.Char(string='Code', index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)
    description = fields.Text(string='Description')
    product_tmpl_ids = fields.Many2many(
        'product.template', 'vuma_stock_group_product_rel',
        'group_id', 'product_tmpl_id', string='Products')
    product_count = fields.Integer(
        string='Products', compute='_compute_product_count')

    @api.depends('product_tmpl_ids')
    def _compute_product_count(self):
        for group in self:
            group.product_count = len(group.product_tmpl_ids)

    @api.model
    def vuma_board_snapshot(self, search=None, limit=500):
        return _vuma_stock_board_snapshot(self, 'vuma_stock_group_ids', True,
                                          search, limit)

    @api.model
    def vuma_board_assign(self, item_ids, target_group_id=None,
                          source_group_id=None):
        return _vuma_stock_board_assign(
            self, 'vuma_stock_group_ids', True, item_ids,
            target_group_id, source_group_id)

    @api.model
    def vuma_board_quick_create(self, name):
        return _vuma_stock_board_quick_create(self, name)


class ProductCategory(models.Model):
    _inherit = 'product.category'

    @api.model
    def vuma_board_snapshot(self, search=None, limit=500):
        return _vuma_stock_board_snapshot(self, 'categ_id', False,
                                          search, limit)

    @api.model
    def vuma_board_assign(self, item_ids, target_group_id=None,
                          source_group_id=None):
        return _vuma_stock_board_assign(
            self, 'categ_id', False, item_ids,
            target_group_id, source_group_id)

    @api.model
    def vuma_board_quick_create(self, name):
        return _vuma_stock_board_quick_create(self, name)


class VumaDepartmentBoard(models.Model):
    _inherit = 'vuma.department'

    @api.model
    def vuma_board_snapshot(self, search=None, limit=500):
        return _vuma_stock_board_snapshot(self, 'vuma_department_id', False,
                                          search, limit)

    @api.model
    def vuma_board_assign(self, item_ids, target_group_id=None,
                          source_group_id=None):
        return _vuma_stock_board_assign(
            self, 'vuma_department_id', False, item_ids,
            target_group_id, source_group_id)

    @api.model
    def vuma_board_quick_create(self, name):
        return _vuma_stock_board_quick_create(self, name)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vuma_stock_group_ids = fields.Many2many(
        'vuma.stock.group', 'vuma_stock_group_product_rel',
        'product_tmpl_id', 'group_id', string='Stock Groups')


# ----------------------------------------------------------------------
# Shared stock board helpers
# ----------------------------------------------------------------------
def _vuma_stock_group_meta(group):
    parts = []
    code = getattr(group, 'code', False)
    if code:
        parts.append(code)
    company = getattr(group, 'company_id', False)
    if company:
        parts.append(company.name)
    return ' · '.join(parts)


def _vuma_stock_group_description(group):
    return getattr(group, 'description', False) or getattr(group, 'note', False) or ''


def _vuma_stock_card(template, field_name, group_names_by_id, group_ids):
    category = template.categ_id.display_name if template.categ_id else ''
    department = template.vuma_department_id.name if template.vuma_department_id else ''
    company = template.company_id.name if template.company_id else ''
    uom = template.uom_id.name if template.uom_id else ''
    if field_name == 'categ_id':
        meta_parts = [department, uom, company]
    elif field_name == 'vuma_department_id':
        meta_parts = [category, uom, company]
    else:
        meta_parts = [category, department, company]
    meta = ' · '.join(part for part in meta_parts if part)
    return {
        'id': template.id,
        'name': template.name or '',
        'ref': template.default_code or template.barcode or '',
        'category': category,
        'department': department,
        'company': company,
        'uom': uom,
        'meta': meta,
        'group_ids': group_ids,
        'group_names': [group_names_by_id[gid] for gid in group_ids],
    }


def _vuma_stock_board_snapshot(model_recordset, field_name, multi,
                               search=None, limit=500):
    model_recordset.check_access('read')
    search = (search or '').strip()
    limit = _vuma_board_limit(limit)
    groups = model_recordset.search([])
    group_names_by_id = {}
    for group in groups:
        group_names_by_id[group.id] = (
            getattr(group, 'complete_name', False)
            or getattr(group, 'display_name', False)
            or group.name)
    group_cards = {group.id: [] for group in groups}
    Product = model_recordset.env['product.template'].sudo()
    domain = [('active', '=', True), ('type', '!=', 'service')]
    if search:
        domain += [
            '|', '|', '|', '|',
            ('name', 'ilike', search),
            ('default_code', 'ilike', search),
            ('barcode', 'ilike', search),
            ('categ_id.name', 'ilike', search),
            ('vuma_department_id.name', 'ilike', search),
        ]
    total_count = Product.search_count(domain)
    templates = Product.search(domain, order='name, id', limit=limit)
    ungrouped = []
    for template in templates:
        value = template[field_name]
        if multi:
            raw_ids = value.ids
        else:
            raw_ids = value.ids if value else []
        group_ids = [gid for gid in raw_ids if gid in group_names_by_id]
        card = _vuma_stock_card(template, field_name, group_names_by_id,
                                group_ids)
        if not group_ids:
            ungrouped.append(card)
        for group_id in group_ids:
            group_cards[group_id].append(card)
    return {
        'groups': [{
            'id': group.id,
            'name': group_names_by_id[group.id],
            'code': getattr(group, 'code', False) or '',
            'description': _vuma_stock_group_description(group),
            'meta': _vuma_stock_group_meta(group),
            'count': len(group_cards[group.id]),
            'items': group_cards[group.id],
        } for group in groups],
        'ungrouped': ungrouped,
        'total_items': total_count,
        'shown_items': len(templates),
        'truncated': total_count > len(templates),
        'limit': limit,
        'search': search,
    }


def _vuma_stock_board_assign(model_recordset, field_name, multi, item_ids,
                             target_group_id=None, source_group_id=None):
    model_recordset.check_access('write')
    ids = []
    for item in item_ids or []:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise ValidationError(_('Select at least one stock item to allocate.'))
    Product = model_recordset.env['product.template']
    products = Product.browse(ids).exists()
    if not products:
        raise ValidationError(_('The selected stock items were not found.'))
    target = None
    if target_group_id:
        target = model_recordset.browse(int(target_group_id)).exists()
        if not target:
            raise ValidationError(_('Target classification not found.'))
    source = None
    if source_group_id:
        source = model_recordset.browse(int(source_group_id)).exists()
    if target:
        if multi:
            commands = []
            if source and source != target:
                commands.append(Command.unlink(source.id))
            commands.append(Command.link(target.id))
            products.write({field_name: commands})
        else:
            products.write({field_name: target.id})
        message = _(
            '%(count)s stock item(s) allocated to %(target)s.',
            count=len(products), target=target.display_name)
    else:
        products.write({
            field_name: [Command.clear()] if multi else False,
        })
        message = _(
            '%(count)s stock item(s) removed from all %(model)s.',
            count=len(products), model=model_recordset._description.lower())
    return {'ok': True, 'updated': len(products), 'message': message}


def _vuma_stock_board_quick_create(model_recordset, name):
    model_recordset.check_access('create')
    name = (name or '').strip()
    if not name:
        raise ValidationError(_('Enter a name first.'))
    existing = model_recordset.search([('name', '=ilike', name)], limit=1)
    if existing:
        return {
            'id': existing.id,
            'existing': True,
            'message': _('%(name)s already exists.', name=existing.display_name),
        }
    record = model_recordset.create({'name': name})
    return {
        'id': record.id,
        'existing': False,
        'message': _('%(model)s %(name)s created.',
                     model=model_recordset._description.replace('Stock ', ''),
                     name=record.display_name),
    }
