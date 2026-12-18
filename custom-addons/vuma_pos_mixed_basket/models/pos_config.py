# -*- coding: utf-8 -*-
"""Mixed basket switch on the Point of Sale configuration.

A till flagged as a *Mixed Basket Till* may hold Trade Rite and Siyaya DC
goods in one basket. The flag is the only trigger: product and tax loading
are widened to both trading companies, and a paid basket is split into one
``pos.order`` per company (see ``pos_order``).

Enabling the flag also prepares everything the split needs so the cashier
is never blocked at the till:

* a default customer, because every mixed basket is invoiced per company;
* one payment method per type (cash/bank) in each trading company, so the
  foreign company's tenders can be settled from its own journals. These
  methods are deliberately **not** linked to any ``pos.config``, so the
  payment screen never offers them -- only the split uses them.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PosConfig(models.Model):
    _inherit = 'pos.config'

    vuma_mixed_basket = fields.Boolean(
        string='Mixed Basket Till',
        default=False,
        help="Scan Trade Rite and Siyaya DC goods into one basket and take "
             "one payment. The basket is split into one sale per company "
             "when it is paid, with a till slip for each company.",
    )

    # ------------------------------------------------------------------
    # Trading companies
    # ------------------------------------------------------------------
    def _vuma_trading_companies(self):
        """The two trading companies (Trade Rite, Siyaya DC)."""
        return self.env.user.sudo()._vuma_trading_companies()

    def _vuma_other_trading_company(self):
        """The trading company this till does not belong to.

        Returns an empty recordset when this till is not run from one of the
        two trading companies (the configuration constraint refuses that).
        """
        self.ensure_one()
        return self._vuma_trading_companies() - self.company_id

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    @api.constrains('vuma_mixed_basket', 'company_id')
    def _check_vuma_mixed_basket_company(self):
        for config in self:
            if config.vuma_mixed_basket and config.company_id not in config._vuma_trading_companies():
                raise UserError(_(
                    "Mixed basket tills must run from Trade Rite or Siyaya "
                    "DC: '%(config)s' runs from %(company)s.",
                    config=config.display_name,
                    company=config.company_id.display_name,
                ))

    def write(self, vals):
        res = super().write(vals)
        if vals.get('vuma_mixed_basket'):
            for config in self:
                config._vuma_setup_mixed_basket()
        return res

    def _vuma_setup_mixed_basket(self):
        """Prepare the till so a mixed basket can always be invoiced and paid."""
        self.ensure_one()
        if not self.journal_id:
            raise UserError(_(
                "Set an Invoice Journal on '%(config)s' before enabling mixed "
                "baskets: every mixed basket is invoiced once per company.",
                config=self.display_name,
            ))
        if not self.default_partner_id:
            self.default_partner_id = self._vuma_walkin_partner().id
        for company in self._vuma_trading_companies():
            self.env['pos.payment.method']._vuma_ensure_company_methods(company)

    # ------------------------------------------------------------------
    # Reading both companies from one till
    # ------------------------------------------------------------------
    def _vuma_company_context(self):
        """Context in which both trading companies can be read and written.

        The Point of Sale pins ``allowed_company_ids`` to the till's own
        company, which hides the other company's products, taxes, orders and
        payments behind the multi-company record rules. A mixed till widens
        that context -- but only for cashiers who are actually allowed to
        work in both companies, so an unauthorised user keeps the normal
        single-company behaviour (and its clear error at sale time) instead
        of an obscure AccessError the moment the till opens.

        The till's company stays first, so ``env.company`` does not move.
        """
        self.ensure_one()
        context = dict(self.env.context)
        if not self.vuma_mixed_basket:
            return context
        trading = self._vuma_trading_companies()
        if not trading or not trading <= self.env.user.company_ids:
            return context
        allowed = list(context.get('allowed_company_ids') or self.env.company.ids)
        for company in trading:
            if company.id not in allowed:
                allowed.append(company.id)
        context['allowed_company_ids'] = allowed
        return context

    def _vuma_walkin_partner(self):
        """The shared walk-in customer used when no customer is selected."""
        Partner = self.env['res.partner'].sudo()
        partner = Partner.search([
            ('name', '=', 'Point of Sale Customer'),
            ('company_id', '=', False),
        ], limit=1)
        if not partner:
            partner = Partner.create({
                'name': 'Point of Sale Customer',
                'company_id': False,
            })
        return partner

    def init(self):
        """Restore the shared-record branch of the till statement rules.

        POS cash statements carry no company of their own -- their journal
        is computed from the statement lines, which can be empty -- and the
        upstream ``account`` rules therefore tolerate ``company_id IS NULL``
        (``company_ids + [False]``). A database-wide record-rule repair in
        this deployment had rewritten those two rules while adding the
        trading-company branch, but *dropped* the NULL allowance, so every
        invoice-time write on a till's statement died on a bare
        AccessError. Idempotent: rules that already tolerate NULL stay
        untouched, which also keeps a plain upstream database unchanged.
        """
        rules = self.env['ir.access'].sudo().search([
            ('model_id.model', 'in', [
                'account.bank.statement',
                'account.bank.statement.line',
            ]),
            ('group_id', '=', False),
            ('active', '=', True),
            ('domain', 'ilike', 'company_ids'),
            ('domain', 'not ilike', 'False'),
        ])
        if not rules:
            return
        trading = self.env.user.sudo()._vuma_trading_companies().ids
        rules.write({
            'domain': (
                "['|', '|', ('company_id', 'in', company_ids), "
                "('company_id', '=', False), "
                "('company_id', 'in', %s)]" % (trading,)
            ),
        })
        # ``ir.access.write`` invalidates the access caches itself.
