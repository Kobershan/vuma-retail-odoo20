# -*- coding: utf-8 -*-
"""Price lists, per-packaging selling prices and the discount caps.

The **Costing** tab works out what one unit costs: the supplier's price
points, Gross Cost, every landed cost on top of them and the Nett Cost they
add up to.  The **Prices** tab -- this file -- turns that cost into a selling
price, once for the item itself and once per price-list row::

    Base price (per unit)      Markup %          one of these four is typed,
                       Markup Value          the other three are worked out
                       Selling excl VAT      from the Nett Cost, exactly the
                       Selling incl VAT      way the Costing tab did it

    Price list rows           Price list        COD, Account or Intercompany
                              Min Qty           the quantity break the price
                                                starts at
                              Packaging         the pack size being priced
                                                (Single, 6 Pack, Case of 24)
                              Landed cost       read only: Nett Cost of one
                                                unit x the Unit Size
                              Markup %          one of these four is typed,
                              Markup Value      the other three follow it
                              Selling excl VAT  :
                              Selling incl VAT  :

A row's Landed cost is never typed: it is the Nett Cost from the Costing tab
multiplied by the packaging's unit size, so pricing a 6 Pack or a case of 24
is the same arithmetic as pricing a single, and a cost change on the Costing
tab moves every row at once.

Two caps sit on top of the prices:

* **Maximum Discount %** on the product and on the customer profile.  A rep
  may not discount a line past the stricter of the two; zero means that cap
  is not set.  The customer cap is the extra discount allowed for somebody
  paying upfront.
* **Allowed Price Lists** on the customer profile.  COD and Account are
  available to every customer; the Intercompany list is reserved for our own
  stores in the group and may only be ticked once the partner carries the
  **Intercompany** tag.

The rows record what a price list charges -- they do not (yet) push the
figures into an Odoo pricelist, so quotations keep using the product's Sales
Price until the pricing engine is wired up.
"""
from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare, float_round

from .access_control import vuma_require
from .product_pricing import (
    ADDITIONAL_COST_FIELDS,
    COST_FIELDS,
    SOLVE_CONTEXT_KEY,
)

#: Set while a price row is writing its own answers, so write() does not try
#: to solve them all over again.
PRICE_LINE_SOLVE_CONTEXT_KEY = 'vuma_price_line_solved'

#: The four figures solved from a row's landed cost, in precedence order.
#: When a write carries exactly one of them, that one is the figure typed.
PRICE_LINE_FIELDS = (
    'vuma_markup_percent',
    'vuma_markup_value',
    'vuma_selling_ex_vat',
    'vuma_selling_inc_vat',
)

#: Seeded price lists, by xml id.
PRICE_LIST_COD_XMLID = 'vuma_retail_ops.price_list_cod'
PRICE_LIST_ACCOUNT_XMLID = 'vuma_retail_ops.price_list_account'
PRICE_LIST_INTERCOMPANY_XMLID = 'vuma_retail_ops.price_list_intercompany'

#: What every customer starts with, and the tag that unlocks the third one.
DEFAULT_PRICE_LISTS = (PRICE_LIST_COD_XMLID, PRICE_LIST_ACCOUNT_XMLID)
INTERCOMPANY_CATEGORY_XMLID = 'vuma_retail_ops.partner_category_intercompany'


def _default_price_list(model):
    """Account is the everyday list, so a new row starts there."""
    record = model.env.ref(PRICE_LIST_ACCOUNT_XMLID, raise_if_not_found=False)
    return record.id if record else False


class VumaPriceList(models.Model):
    """One list a customer can be charged on: COD, Account, Intercompany."""

    _name = 'vuma.price.list'
    _description = 'Price List'
    _order = 'sequence, id'
    _rec_name = 'name'

    name = fields.Char(
        string='Price List', required=True, translate=True,
        help='How the list is written, for example COD Price List.')
    code = fields.Char(
        string='Code', index='btree_not_null',
        help='Stable key used in code and imports, for example cod.')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    intercompany = fields.Boolean(
        string='Intercompany Only',
        help='Tick for a list that may only be charged to our own stores in '
             'the group. A customer profile can only carry it once the '
             'partner has the Intercompany tag.')
    product_line_count = fields.Integer(
        string='Price Rows', compute='_compute_product_line_count',
        help='How many products carry a price on this list.')

    _code_uniq = models.Constraint(
        'unique(code)',
        'A price list code can only be used once.')

    @api.depends()
    def _compute_product_line_count(self):
        Line = self.env['vuma.product.price.line']
        for price_list in self:
            price_list.product_line_count = Line.search_count([
                ('price_list_id', '=', price_list.id),
            ])


class VumaProductPriceLine(models.Model):
    """One price: a packaging on a price list, worked out from landed cost."""

    _name = 'vuma.product.price.line'
    _description = 'Product Price List Line'
    _order = 'template_id, sequence, id'
    _rec_name = 'price_list_id'

    template_id = fields.Many2one(
        'product.template', string='Item', required=True,
        ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    price_list_id = fields.Many2one(
        'vuma.price.list', string='Price List', required=True,
        ondelete='restrict', index=True, default=_default_price_list,
        help='Which list this price belongs to: COD, Account or '
             'Intercompany.')
    min_qty = fields.Float(
        string='Min Qty', digits='Product Unit of Measure', default=1.0,
        help='The smallest quantity this price is quoted for. Rows with a '
             'bigger Min Qty are the quantity breaks, so buying by the case '
             'can be priced differently from buying a single.')
    pack_line_id = fields.Many2one(
        'vuma.product.pack.line', string='Packaging (unit size)',
        ondelete='set null',
        domain="[('template_id', '=', template_id)]",
        help='The pack size this row prices: Single, 6 Pack, Case of 24... '
             'Leave empty to price one unit.')
    units = fields.Float(
        string='Unit Size', digits='Product Unit', default=1.0,
        help='How many base units one packaging of this row holds. The '
             'Landed cost is the item\'s Nett Cost multiplied by this '
             'number, and it fills itself in when a packaging is chosen.')
    landed_cost = fields.Float(
        string='Landed Cost', digits='Product Price',
        compute='_compute_landed_cost',
        help='Read only: the Nett Cost of one unit from the Costing tab '
             'multiplied by the Unit Size. Change the costs on the Costing '
             'tab to move it.')
    vuma_markup_percent = fields.Float(
        string='Markup %', digits=(16, 6), min_display_digits=2, default=0.0,
        help='Markup on the landed cost of this packaging.')
    vuma_markup_value = fields.Float(
        string='Markup Value', digits='Product Price', default=0.0,
        help='Profit on this packaging: selling price excluding VAT minus '
             'its landed cost.')
    vuma_selling_ex_vat = fields.Float(
        string='Selling Excl VAT', digits='Product Price', default=0.0,
        help='Landed cost plus the markup value, before VAT.')
    vuma_selling_inc_vat = fields.Float(
        string='Selling Incl VAT', digits='Product Price', default=0.0,
        help='The shelf price: selling excluding VAT plus VAT.')
    gross_profit_percent = fields.Float(
        string='Gross Profit %', digits=(16, 2),
        compute='_compute_vuma_price_margins', readonly=True,
        help='Profit as a percentage of the selling price excluding VAT: '
             '(selling excl VAT - landed cost) / selling excl VAT x 100.')
    vat_percent = fields.Float(
        string='VAT %', digits='Product Price',
        compute='_compute_vuma_price_margins', readonly=True,
        help='The item\'s VAT rate, taken from its sales taxes.')
    vuma_pricing_driver = fields.Selection([
        ('vuma_markup_percent', 'Markup %'),
        ('vuma_markup_value', 'Markup Value'),
        ('vuma_selling_ex_vat', 'Selling Excl VAT'),
        ('vuma_selling_inc_vat', 'Selling Incl VAT'),
    ], string='Price Source', default='vuma_markup_percent',
        help='Which of the four figures was typed by hand on this row. The '
             'other three are worked out from it.')
    currency_id = fields.Many2one(
        related='template_id.currency_id', readonly=True)

    # ------------------------------------------------------------------ maths

    @api.depends(
        'template_id.vuma_nett_cost', 'template_id.vuma_gross_cost',
        'units', 'pack_line_id.units_per_pack')
    def _compute_landed_cost(self):
        for line in self:
            line.landed_cost = line._vuma_round_field(
                'landed_cost', line._vuma_landed_cost_value())

    def _vuma_units_value(self):
        """How many base units one packaging of this row holds."""
        self.ensure_one()
        # A packaging row prices the pack itself: the pack's own unit size
        # wins, so changing the pack (6 Pack -> 12 Pack) moves the landed cost
        # without the row having to be touched.
        if self.pack_line_id and self.pack_line_id.units_per_pack:
            return self.pack_line_id.units_per_pack
        if self.units:
            return self.units
        return 1.0

    def _vuma_landed_cost_value(self):
        """Nett cost of one unit (Costing tab) x this row's unit size."""
        self.ensure_one()
        template = self.template_id
        if not template:
            return 0.0
        return template._vuma_nett_cost_value() * self._vuma_units_value()

    def _vuma_vat_rate_value(self):
        """The item's VAT rate as a fraction, for the inclusive price."""
        self.ensure_one()
        template = self.template_id
        if not template:
            return 0.0
        return (template._vuma_vat_percent_value() or 0.0) / 100.0

    @api.depends('template_id.vuma_nett_cost', 'template_id.vuma_gross_cost',
                 'units', 'pack_line_id.units_per_pack',
                 'vuma_selling_ex_vat', 'template_id.vuma_vat_percent',
                 'template_id.taxes_id', 'template_id.taxes_id.amount')
    def _compute_vuma_price_margins(self):
        for line in self:
            landed = line._vuma_landed_cost_value()
            selling_ex = line.vuma_selling_ex_vat or 0.0
            line.gross_profit_percent = (
                (selling_ex - landed) / selling_ex * 100.0
                if selling_ex else 0.0)
            line.vat_percent = (
                line.template_id._vuma_vat_percent_value()
                if line.template_id else 0.0)

    def _vuma_round_field(self, field_name, value):
        """Round ``value`` the way ``field_name`` is stored."""
        self.ensure_one()
        digits = self._fields[field_name].get_digits(self.env)
        return float_round(value, precision_digits=digits[1]) if digits else value

    def _vuma_pricing_solution(self, driver=None):
        """The four figures on this row, starting from the pinned one."""
        self.ensure_one()
        driver = driver or self.vuma_pricing_driver or 'vuma_markup_percent'
        landed = self._vuma_landed_cost_value()
        rate = self._vuma_vat_rate_value()

        if driver == 'vuma_markup_percent':
            markup_value = landed * (self.vuma_markup_percent or 0.0) / 100.0
            selling_ex = landed + markup_value
        elif driver == 'vuma_markup_value':
            markup_value = self.vuma_markup_value or 0.0
            selling_ex = landed + markup_value
        elif driver == 'vuma_selling_ex_vat':
            selling_ex = self.vuma_selling_ex_vat or 0.0
            markup_value = selling_ex - landed
        else:
            selling_ex = (
                (self.vuma_selling_inc_vat or 0.0) / (1.0 + rate)
                if rate > -1.0 else 0.0)
            markup_value = selling_ex - landed

        markup_percent = (markup_value / landed * 100.0) if landed else 0.0
        return {
            'vuma_markup_percent': markup_percent,
            'vuma_markup_value': markup_value,
            'vuma_selling_ex_vat': selling_ex,
            'vuma_selling_inc_vat': selling_ex * (1.0 + rate),
        }

    # ----------------------------------------------------------------- solve

    @api.model
    def _vuma_pricing_driver_from_vals(self, vals):
        """Which figure does this change pin down?

        One figure sent on its own is somebody typing it; several figures
        together are this solver's own answer coming back, so the stored pin
        is kept.
        """
        pinned = vals.get('vuma_pricing_driver')
        if pinned in PRICE_LINE_FIELDS:
            return pinned
        sent = [name for name in PRICE_LINE_FIELDS if name in vals]
        return sent[0] if len(sent) == 1 else False

    def _vuma_solve_pricing(self, provided=()):
        """Fill in every figure on the row the caller did not supply.

        ``provided`` names the fields that arrived with the change; those are
        left exactly as sent and everything else is worked out from the
        pinned figure.
        """
        provided = set(provided)
        for line in self:
            if not line.template_id:
                continue
            driver = line.vuma_pricing_driver or 'vuma_markup_percent'
            solution = line._vuma_pricing_solution(driver)
            values = {}
            for field_name, value in solution.items():
                if field_name == driver or field_name in provided:
                    continue
                current = line[field_name] or 0.0
                target = line._vuma_round_field(field_name, value)
                if float_compare(current, target, precision_digits=6):
                    values[field_name] = value
            if values:
                line.with_context(**{
                    PRICE_LINE_SOLVE_CONTEXT_KEY: True,
                }).write(values)
        return True

    # --------------------------------------------------------- ORM overrides

    @api.model
    def _vuma_units_from_pack_vals(self, vals):
        """Picking a packaging brings that pack's unit size with it.

        A row created or updated with a packaging but no unit size takes the
        pack's converted size, so the Landed cost prices the pack rather than
        a single.  A unit size sent by hand is left alone.
        """
        pack_id = vals.get('pack_line_id')
        if not pack_id or 'units' in vals:
            return vals
        units = self.env['vuma.product.pack.line'].browse(
            pack_id).units_per_pack
        return dict(vals, units=units) if units else vals

    def _vuma_prune_pricing_vals(self, vals):
        """Drop contradictory figures from a multi-figure write.

        The client sends the whole row when it saves, which is fine while the
        figures agree with the pinned one.  A hand-made RPC call can send four
        figures that contradict each other, so when more than one arrives we
        keep only the pinned figure (or the stored pin) and let the solver
        work the other three out again.
        """
        sent = [name for name in PRICE_LINE_FIELDS if name in vals]
        if len(sent) <= 1:
            return vals
        pinned = vals.get('vuma_pricing_driver')
        if pinned not in PRICE_LINE_FIELDS:
            pinned = (
                self[:1].vuma_pricing_driver or 'vuma_markup_percent')
        return {
            name: value for name, value in vals.items()
            if name not in PRICE_LINE_FIELDS or name == pinned
        }

    def write(self, vals):
        if self.env.context.get(PRICE_LINE_SOLVE_CONTEXT_KEY):
            return super().write(vals)
        # The landed cost is derived from the Costing tab and the pack; a
        # typed one must never poison the cache or the price chain.
        vals = {
            name: value for name, value in vals.items()
            if name != 'landed_cost'
        }
        if any(name in vals for name in PRICE_LINE_FIELDS):
            vuma_require(
                self.env, 'action.price_edit',
                _('You are not allowed to change selling prices.'))
        vals = self._vuma_prune_pricing_vals(vals)
        driver = self._vuma_pricing_driver_from_vals(vals)
        if driver:
            vals = dict(vals, vuma_pricing_driver=driver)
        vals = self._vuma_units_from_pack_vals(vals)
        res = super().write(vals)
        if any(name in vals for name in PRICE_LINE_FIELDS + (
                'units', 'pack_line_id', 'template_id')):
            self._vuma_solve_pricing(vals)
        return res

    @api.model_create_multi
    def create(self, vals_list):
        vuma_require(
            self.env, 'action.price_edit',
            _('You are not allowed to change selling prices.'))
        cleaned = []
        for vals in vals_list:
            vals = {
                name: value for name, value in vals.items()
                if name != 'landed_cost'
            }
            vals = self._vuma_prune_pricing_vals(vals)
            vals = self._vuma_units_from_pack_vals(vals)
            cleaned.append(vals)
        for vals in cleaned:
            driver = self._vuma_pricing_driver_from_vals(vals)
            if driver:
                vals['vuma_pricing_driver'] = driver
        lines = super().create(cleaned)
        for line, vals in zip(lines, cleaned):
            # Whatever arrived stays as sent (``vals`` doubles as the list of
            # provided figures); the rest is worked out from the landed cost.
            line._vuma_solve_pricing(vals)
        return lines

    @api.constrains(
        'min_qty', 'units', 'vuma_selling_ex_vat', 'vuma_selling_inc_vat')
    def _check_vuma_price_values(self):
        for line in self:
            for name in ('min_qty', 'units'):
                if float_compare(
                        line[name] or 0.0, 0.0, precision_digits=4) < 0:
                    raise ValidationError(_(
                        '%(field)s cannot be negative.',
                        field=line._fields[name].string))
            for name in ('vuma_selling_ex_vat', 'vuma_selling_inc_vat'):
                if float_compare(
                        line[name] or 0.0, 0.0, precision_digits=6) < 0:
                    raise ValidationError(_(
                        'The selling price of a price-list row cannot be '
                        'negative.'))

    # ------------------------------------------------------------- onchange

    def _vuma_solve_onchange(self, driver=None):
        """Fill the form in the same way write() fills the database."""
        for line in self:
            if not line.template_id:
                continue
            pinned = (
                driver or line.vuma_pricing_driver or 'vuma_markup_percent')
            solution = line._vuma_pricing_solution(pinned)
            for field_name, value in solution.items():
                if field_name == pinned:
                    continue
                line[field_name] = value

    def _vuma_pin_onchange(self, driver):
        """Pin ``driver`` when the user really typed into it.

        The form fires this again for every figure the solver has just filled
        in; those answers agree with the pinned figure and so leave it alone.
        """
        for line in self:
            pinned = line.vuma_pricing_driver or 'vuma_markup_percent'
            if driver != pinned:
                implied = line._vuma_pricing_solution(pinned)[driver]
                typed = line[driver] or 0.0
                if not float_compare(
                        typed,
                        line._vuma_round_field(driver, implied),
                        precision_digits=6):
                    continue
            line.vuma_pricing_driver = driver
            line._vuma_solve_onchange(driver)

    @api.onchange('vuma_markup_percent')
    def _onchange_vuma_markup_percent(self):
        self._vuma_pin_onchange('vuma_markup_percent')

    @api.onchange('vuma_markup_value')
    def _onchange_vuma_markup_value(self):
        self._vuma_pin_onchange('vuma_markup_value')

    @api.onchange('vuma_selling_ex_vat')
    def _onchange_vuma_selling_ex_vat(self):
        self._vuma_pin_onchange('vuma_selling_ex_vat')

    @api.onchange('vuma_selling_inc_vat')
    def _onchange_vuma_selling_inc_vat(self):
        self._vuma_pin_onchange('vuma_selling_inc_vat')

    @api.onchange('pack_line_id')
    def _onchange_vuma_pack_line(self):
        for line in self:
            if not line.pack_line_id:
                continue
            if line.pack_line_id.units_per_pack:
                line.units = line.pack_line_id.units_per_pack
            line._vuma_solve_onchange()

    @api.onchange('units')
    def _onchange_vuma_units(self):
        self._vuma_solve_onchange()


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vuma_price_line_ids = fields.One2many(
        'vuma.product.price.line', 'template_id', string='Price Lists',
        copy=True)
    vuma_max_discount_percent = fields.Float(
        string='Maximum Discount %', digits=(5, 2), default=0.0,
        help='The most a rep may knock off this item for a customer paying '
             'upfront. Leave at 0 for no cap of its own: when the customer '
             'profile also carries a cap, the stricter of the two applies.')

    def _vuma_solve_pricing(self, provided=()):
        """Solve the base price, price-list rows and pack rows together."""
        res = super()._vuma_solve_pricing(provided)
        self.vuma_price_line_ids._vuma_solve_pricing()
        if 'vuma_pack_line_ids' in self._fields:
            self.vuma_pack_line_ids._vuma_recompute_pack_pricing()
        return res

    @api.constrains(
        'vuma_gross_cost', 'vuma_import_duty_percent',
        *ADDITIONAL_COST_FIELDS,
        'vuma_max_discount_percent',
        'vuma_selling_ex_vat', 'vuma_selling_inc_vat',
    )
    def _check_vuma_price_inputs(self):
        for template in self:
            for name in COST_FIELDS + (
                    'vuma_selling_ex_vat', 'vuma_selling_inc_vat'):
                if float_compare(
                        template[name] or 0.0, 0.0, precision_digits=4) < 0:
                    raise ValidationError(_(
                        '%(field)s cannot be negative.',
                        field=template._fields[name].string))
            cap = template.vuma_max_discount_percent or 0.0
            if (float_compare(cap, 0.0, precision_digits=2) < 0
                    or float_compare(cap, 100.0, precision_digits=2) > 0):
                raise ValidationError(_(
                    'The Maximum Discount %% must be between 0 and 100.'))

    def write(self, vals):
        if ('vuma_max_discount_percent' in vals
                and not self.env.context.get(SOLVE_CONTEXT_KEY)):
            new_cap = vals.get('vuma_max_discount_percent') or 0.0
            if any(
                float_compare(
                    template.vuma_max_discount_percent or 0.0,
                    new_cap, precision_digits=2)
                for template in self
            ):
                vuma_require(
                    self.env, 'action.price_edit',
                    _('You are not allowed to change maximum discounts.'))
        res = super().write(vals)
        if ('vuma_price_line_ids' in vals
                and not self.env.context.get(SOLVE_CONTEXT_KEY)):
            # Rows changed through the item form: make sure every row still
            # agrees with the landed cost and the item's VAT rate.
            self.vuma_price_line_ids._vuma_solve_pricing()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('vuma_max_discount_percent'):
                vuma_require(
                    self.env, 'action.price_edit',
                    _('You are not allowed to change maximum discounts.'))
        return super().create(vals_list)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    vuma_allowed_price_list_ids = fields.Many2many(
        'vuma.price.list', 'vuma_partner_price_list_rel',
        'partner_id', 'price_list_id',
        string='Allowed Price Lists',
        help='Price lists this customer may be charged on. COD and Account '
             'are available to every customer; the Intercompany list is '
             'reserved for our own stores in the group and can only be '
             'added once the partner carries the Intercompany tag.')
    vuma_max_discount_percent = fields.Float(
        string='Maximum Discount %', digits=(5, 2), default=0.0,
        help='The extra discount a rep may give this customer for paying '
             'upfront. Leave at 0 for no cap of its own: when the product '
             'also carries a cap, the stricter of the two applies.')

    def _vuma_default_price_list_ids(self):
        """COD and Account: what every customer starts with."""
        ids = []
        for xmlid in DEFAULT_PRICE_LISTS:
            record = self.env.ref(xmlid, raise_if_not_found=False)
            if record:
                ids.append(record.id)
        return ids

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if ('vuma_allowed_price_list_ids' in fields_list
                and 'vuma_allowed_price_list_ids' not in res):
            res['vuma_allowed_price_list_ids'] = [
                Command.set(self._vuma_default_price_list_ids())]
        return res

    @api.model
    def _vuma_apply_commands(self, current_ids, raw):
        """Apply an x2many command list to ``current_ids`` and return the set."""
        ids = set(current_ids)
        for command in raw:
            if isinstance(command, int):
                ids.add(command)
                continue
            code = command[0]
            if code == Command.UNLINK:
                ids.discard(command[1])
            elif code == Command.LINK:
                ids.add(command[1])
            elif code == Command.CLEAR:
                ids = set()
            elif code == Command.SET:
                ids = set(command[2] or [])
        return ids

    @api.model
    def _vuma_price_list_ids_from_vals(self, vals):
        """The list ids a write or create command set asks for.

        ``None`` means the payload did not mention the field at all, so the
        default (COD + Account) applies.
        """
        raw = vals.get('vuma_allowed_price_list_ids')
        if raw is None:
            return None
        return self._vuma_apply_commands([], raw)

    def _vuma_intercompany_tag_change(self, vals):
        """True when this write adds or removes the Intercompany tag."""
        raw = vals.get('category_id')
        category = self._vuma_intercompany_category()
        if raw is None or not category:
            return False
        for partner in self:
            was = category in partner.category_id
            will_be = category.id in self._vuma_apply_commands(
                partner.category_id.ids, raw)
            if was != will_be:
                return True
        return False

    @api.model
    def _vuma_create_requests_intercompany_tag(self, vals):
        category = self._vuma_intercompany_category()
        if not category:
            return False
        ids = self._vuma_apply_commands([], vals.get('category_id') or [])
        return category.id in ids

    def write(self, vals):
        guarded = 'vuma_allowed_price_list_ids' in vals
        if 'vuma_max_discount_percent' in vals:
            new_cap = vals.get('vuma_max_discount_percent') or 0.0
            if any(
                float_compare(
                    partner.vuma_max_discount_percent or 0.0,
                    new_cap, precision_digits=2)
                for partner in self
            ):
                guarded = True
        if self._vuma_intercompany_tag_change(vals):
            guarded = True
        if guarded:
            vuma_require(
                self.env, 'action.price_edit',
                _('You are not allowed to change customer price lists, '
                  'maximum discounts or the Intercompany tag.'))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        default_ids = set(self._vuma_default_price_list_ids())
        for vals in vals_list:
            cap = vals.get('vuma_max_discount_percent') or 0.0
            ids = self._vuma_price_list_ids_from_vals(vals)
            extra = bool(ids is not None and (ids - default_ids))
            tagged = self._vuma_create_requests_intercompany_tag(vals)
            if extra or tagged or float_compare(
                    cap, 0.0, precision_digits=2) > 0:
                vuma_require(
                    self.env, 'action.price_edit',
                    _('You are not allowed to change customer price lists, '
                      'maximum discounts or the Intercompany tag.'))
        return super().create(vals_list)

    @api.constrains('vuma_max_discount_percent')
    def _check_vuma_max_discount_range(self):
        for partner in self:
            cap = partner.vuma_max_discount_percent or 0.0
            if (float_compare(cap, 0.0, precision_digits=2) < 0
                    or float_compare(cap, 100.0, precision_digits=2) > 0):
                raise ValidationError(_(
                    'The Maximum Discount %% must be between 0 and 100.'))

    def _vuma_intercompany_category(self):
        """The seeded partner tag that marks our own stores in the group."""
        return self.env.ref(
            INTERCOMPANY_CATEGORY_XMLID, raise_if_not_found=False)

    def _vuma_is_intercompany_group(self):
        """Is this partner one of our own stores, i.e. tagged Intercompany?"""
        self.ensure_one()
        category = self._vuma_intercompany_category()
        return bool(category) and category in self.category_id

    @api.constrains('vuma_allowed_price_list_ids', 'category_id')
    def _check_vuma_intercompany_price_list(self):
        for partner in self:
            intercompany = partner.vuma_allowed_price_list_ids.filtered(
                'intercompany')
            if intercompany and not partner._vuma_is_intercompany_group():
                raise ValidationError(_(
                    'The Intercompany price list (%(lists)s) is reserved for '
                    'our own stores in the group. Add the "Intercompany" tag '
                    'to %(partner)s first, or take the list off again.',
                    lists=', '.join(intercompany.mapped('name')),
                    partner=partner.display_name))


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.constrains('partner_id', 'order_line')
    def _check_vuma_max_discount(self):
        """A new partner on the order re-checks the lines already on it."""
        for order in self:
            order.order_line._vuma_check_max_discount()


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _vuma_max_discount_cap(self):
        """The strictest discount cap that applies to this line.

        Returns ``None`` when neither the product nor the customer sets a
        cap, so 0 keeps meaning "no cap" rather than "no discount allowed".
        """
        self.ensure_one()
        caps = []
        product = self.product_id
        if product:
            product_cap = product.vuma_max_discount_percent or 0.0
            if product_cap > 0.0:
                caps.append(product_cap)
        partner = self.order_id.partner_id.commercial_partner_id
        if partner:
            customer_cap = partner.vuma_max_discount_percent or 0.0
            if customer_cap > 0.0:
                caps.append(customer_cap)
        return min(caps) if caps else None

    def _vuma_effective_discount(self):
        """The real markdown on the line: discount % and unit price together.

        The discount field alone is not the whole story: a rep who types a
        lower unit price has given exactly the same money away without
        touching the discount.  A pricelist rule is management's own price,
        so its configured discount is the baseline: what the cap polices on
        such a line is any *extra* cut the rep makes against that priced
        result.  Without a rule the whole markdown is measured against the
        price the product or pricelist would have charged.
        """
        self.ensure_one()
        discount = self.discount or 0.0
        if (self.display_type or self._is_global_discount()
                or self.is_downpayment or not self.product_id):
            return discount
        reference = (
            self._get_pricelist_price() if self.pricelist_item_id
            else self._get_display_price())
        if not reference or reference <= 0.0 or not self.price_unit:
            return discount
        paid = (self.price_unit or 0.0) * (1.0 - discount / 100.0)
        return (1.0 - paid / reference) * 100.0

    def _vuma_check_max_discount(self):
        for line in self:
            if line.display_type:
                continue
            cap = line._vuma_max_discount_cap()
            if cap is None:
                continue
            effective = line._vuma_effective_discount()
            if float_compare(effective, cap, precision_digits=4) > 0:
                raise ValidationError(_(
                    'The price on %(line)s works out to a %(discount).2f%% '
                    'discount, more than the %(cap).2f%% allowed. The stricter '
                    'of the product\'s and the customer\'s maximum discount '
                    'applies.',
                    discount=effective,
                    cap=cap,
                    line=line.product_id.display_name or line.name
                    or _('this line')))

    @api.constrains('discount', 'product_id', 'order_id', 'price_unit')
    def _check_vuma_max_discount(self):
        self._vuma_check_max_discount()
