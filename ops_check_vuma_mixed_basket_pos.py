"""Prove, against the real database, that one till sells both companies' goods.

The unit suite in ``custom-addons/vuma_pos_mixed_basket/tests`` proves the
mixed basket inside the test harness.  This script proves the same flow with
the deployment's own data: the real chart of accounts, real journals, and a
cashier whose ``allowed_company_ids`` is pinned to the till company exactly
the way the POS controller pins it for the browser.  It then refuses the
same basket to a single-company cashier, prints both till slips, shows the
closing screen's promise, and closes the drawer.

It builds its own config, products, stock and users inside the shell's
transaction, and ``odoo shell`` rolls back on exit, so it is safe to run
against vuma_dev or live:

    ./venv/bin/python odoo/odoo-bin shell -c odoo.conf -d vuma_dev --no-http \
        < ops_check_vuma_mixed_basket_pos.py

Exit code 0 = every check passed; 1 = something printed FAIL.
"""
import random
import traceback
import uuid as uuidlib

from odoo import Command, api, fields

FAILURES = []


def check(label, condition, detail=''):
    if condition:
        print('  ok    %s' % label)
    else:
        print('  FAIL  %s%s' % (label, ' -- %s' % detail if detail else ''))
        FAILURES.append(label)


def money(amount, expected):
    return abs(amount - expected) < 0.005


def main():
    # ------------------------------------------------------------------
    # Scope: the two trading companies, the till runs from the first.
    # ------------------------------------------------------------------
    Company = env['res.company'].sudo()
    till = Company.search([('name', '=', 'Trade Rite')], limit=1)
    other = Company.search([('name', '=', 'Siyaya DC')], limit=1)
    check('both trading companies exist', bool(till and other),
          'till=%s other=%s' % (till.display_name, other.display_name))
    if not (till and other):
        return
    print('  till : %s (#%s)   other: %s (#%s)'
          % (till.name, till.id, other.name, other.id))

    # ------------------------------------------------------------------
    # Books: each company needs a sale journal to invoice onto, the till
    # needs an income account (products) and a receivable (tender).
    # ------------------------------------------------------------------
    Account = env['account.account'].sudo()
    Journal = env['account.journal'].sudo()

    def find_account(account_type, company):
        # Odoo 20: accounts carry a set of companies, not one company, and
        # archived ones are filtered out by the default active test.
        return Account.search([
            ('account_type', '=', account_type),
            ('company_ids', 'in', [company.id]),
        ], limit=1)

    def find_journal(jtype, company, create_vals=None):
        journal = Journal.search(
            [('type', '=', jtype), ('company_id', '=', company.id)],
            limit=1, order='sequence, id')
        if not journal and create_vals:
            journal = Journal.create(dict(create_vals, company_id=company.id))
            print('  note  created %s journal %r for %s'
                  % (jtype, journal.name, company.name))
        return journal

    sale_till = find_journal('sale', till, {'name': 'Mixed E2E Sale', 'code': 'E2ES'})
    sale_other = find_journal('sale', other, {'name': 'Mixed E2E Sale', 'code': 'E2ES'})
    income_till = find_account('income', till)
    income_other = find_account('income', other)
    receivable = find_account('asset_receivable', till)
    cash_journal = find_journal('cash', till, {'name': 'Mixed E2E Cash', 'code': 'E2EC'})
    check('sale journal on the till company', bool(sale_till))
    check('sale journal on the other company', bool(sale_other))
    check('income account on the till company', bool(income_till))
    check('income account on the other company', bool(income_other))
    check('receivable account on the till company', bool(receivable))
    check('cash journal on the till company', bool(cash_journal))
    if not all((sale_till, sale_other, income_till, income_other,
                receivable, cash_journal)):
        return

    # ------------------------------------------------------------------
    # The till: one config, one cash tender, mixed basket switched on.
    # Flipping the flag creates the walk-in customer and the other
    # company's config-less twin tender.
    # ------------------------------------------------------------------
    pricelist = env['product.pricelist'].sudo().search(
        [('company_id', 'in', (False, till.id))], limit=1)
    if not pricelist:
        pricelist = env['product.pricelist'].sudo().create({
            'name': 'Mixed E2E Pricelist',
            'currency_id': till.currency_id.id,
        })

    cash_pm = env['pos.payment.method'].sudo().create({
        'name': 'Mixed E2E Cash',
        'type': 'cash',
        'journal_id': cash_journal.id,
        'receivable_account_id': receivable.id,
        'company_id': till.id,
    })
    config = env['pos.config'].sudo().create({
        'name': 'Mixed Basket E2E',
        'company_id': till.id,
        'journal_id': sale_till.id,
        'pricelist_id': pricelist.id,
        'available_pricelist_ids': [pricelist.id],
        'payment_method_ids': [cash_pm.id],
    })
    config.vuma_mixed_basket = True
    check('till runs as a mixed basket till', config.vuma_mixed_basket)

    twin = env['pos.payment.method'].sudo()._vuma_twin_method(cash_pm, other)
    check('the other company got its own config-less cash tender', bool(twin),
          twin.display_name if twin else 'no twin created')
    walkin = config._vuma_walkin_partner()
    check('walk-in customer exists', bool(walkin))
    if not (twin and walkin):
        return

    # ------------------------------------------------------------------
    # Goods: ours, theirs, and a shared one only they stock -- the source
    # rule has to send it across.
    # ------------------------------------------------------------------
    Product = env['product.product'].sudo()
    categ = env['product.category'].sudo().search([], limit=1)

    domestic = Product.create({
        'name': 'Mixed E2E Domestic', 'is_storable': True,
        'available_in_pos': True, 'categ_id': categ.id,
        'list_price': 100.0, 'taxes_id': [(5, 0, 0)], 'company_id': till.id,
    })
    shared = Product.create({
        'name': 'Mixed E2E Shared', 'is_storable': True,
        'available_in_pos': True, 'categ_id': categ.id,
        'list_price': 50.0, 'taxes_id': [(5, 0, 0)], 'company_id': False,
    })
    foreign = Product.with_company(other).create({
        'name': 'Mixed E2E Foreign', 'is_storable': True,
        'available_in_pos': True, 'categ_id': categ.id,
        'list_price': 50.0, 'taxes_id': [(5, 0, 0)], 'company_id': other.id,
    })
    foreign = Product.browse(foreign.id)  # drop the with_company context

    domestic.with_company(till).write({'property_account_income_id': income_till.id})
    shared.with_company(till).write({'property_account_income_id': income_till.id})
    shared.with_company(other).write({'property_account_income_id': income_other.id})
    foreign.with_company(other).write({'property_account_income_id': income_other.id})

    Warehouse = env['stock.warehouse'].sudo()
    wh_till = Warehouse.search(
        [('company_id', '=', till.id)], order='sequence, id', limit=1)
    wh_other = Warehouse.search(
        [('company_id', '=', other.id)], order='sequence, id', limit=1)
    if not wh_other:
        wh_other = Warehouse.create({
            'name': '%s Warehouse' % other.name,
            'code': 'E2E%s' % other.id,
            'company_id': other.id,
            'partner_id': other.partner_id.id,
        })
    check('warehouse on the till company', bool(wh_till))

    Quant = env['stock.quant'].sudo()
    Quant.create({
        'product_id': domestic.id, 'quantity': 100.0,
        'location_id': wh_till.lot_stock_id.id, 'company_id': till.id,
    })
    for product in (shared, foreign):
        Quant.create({
            'product_id': product.id, 'quantity': 100.0,
            'location_id': wh_other.lot_stock_id.id, 'company_id': other.id,
        })
    print('  note  stock: domestic@%s, shared+foreign@%s'
          % (wh_till.name, wh_other.name))

    # ------------------------------------------------------------------
    # The cashier: a member of both companies (the whole premise of the
    # mixed till) with enough rights to run a till and post an invoice.
    # ------------------------------------------------------------------
    group_ids = []
    for xmlid in ('base.group_user',
                  'point_of_sale.group_pos_manager',
                  'account.group_account_basic',
                  'account.group_account_invoice',
                  'account.group_account_user',
                  'stock.group_stock_user',
                  'stock.group_stock_manager'):
        group = env.ref(xmlid, raise_if_not_found=False)
        if group:
            group_ids.append(group.id)
        else:
            print('  note  group %s not installed, skipped' % xmlid)

    cashier = env['res.users'].with_context(no_reset_password=True).create({
        'name': 'Mixed E2E Cashier',
        'login': 'mixed_e2e_cashier',
        'company_id': till.id,
        'company_ids': [Command.set((till | other).ids)],
        'group_ids': [Command.set(group_ids)],
    })
    restricted = env['res.users'].with_context(no_reset_password=True).create({
        'name': 'Mixed E2E Single-Company Cashier',
        'login': 'mixed_e2e_single',
        'company_id': till.id,
        'company_ids': [Command.set([till.id])],
        'group_ids': [Command.set(group_ids)],
    })
    check('cashier is a member of both companies',
          till in cashier.company_ids and other in cashier.company_ids)

    # The controller pins the browser's context to the till company, so
    # every cashier-side call below runs that way too.  The shell's
    # superuser is not allowed to open a session -- the POS user is.
    cashier_env = api.Environment(
        env.cr, cashier.id, dict(env.context, allowed_company_ids=[till.id]))

    # ------------------------------------------------------------------
    # Open the drawer.
    # ------------------------------------------------------------------
    cashier_env['pos.config'].browse(config.id).open_ui()
    session = config.current_session_id
    check('session opened', bool(session))
    cashier_env['pos.session'].browse(session.id).set_opening_control(0.0, None)
    env.invalidate_all()
    print('  note  session #%s state=%s' % (session.id, session.state))

    # ------------------------------------------------------------------
    # The basket: 100 + 50 + (50 x 2) = 250, tendered with 300 in cash.
    # ------------------------------------------------------------------
    def make_line(product, qty):
        price = config.pricelist_id._get_product_price(product, qty)
        return (0, 0, {
            'id': random.randint(1, 1000000),
            'price_unit': price,
            'product_id': product.id,
            'price_subtotal': price * qty,
            'price_subtotal_incl': price * qty,
            'qty': qty,
            'tax_ids': [(6, 0, [])],
        })

    tender, total = 300.0, 250.0
    basket_lines = [make_line(domestic, 1), make_line(shared, 1),
                    make_line(foreign, 2)]

    def make_payload():
        uuid = uuidlib.uuid4().hex
        return {
            'amount_paid': tender,
            'amount_return': -(tender - total),
            'amount_tax': 0.0,
            'amount_total': total,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': config.default_fiscal_position_id.id or False,
            'pricelist_id': config.pricelist_id.id,
            'name': 'Order %s' % uuid,
            'lines': list(basket_lines),
            'partner_id': walkin.id,
            'session_id': session.id,
            'payment_ids': [(0, 0, {'amount': tender,
                                    'name': fields.Datetime.now(),
                                    'payment_method_id': cash_pm.id})],
            'uuid': uuid,
            'user_id': cashier.id,
            'to_invoice': True,
            'config_id': config.id,
        }

    # ------------------------------------------------------------------
    # Sell it exactly the way the controller serves the browser: the
    # cashier's context is pinned to the till company alone.
    # ------------------------------------------------------------------
    print('\nsyncing the mixed basket as the cashier (context pinned to %s)...'
          % till.name)
    payload = make_payload()
    response = cashier_env['pos.order'].sync_from_ui([payload])
    check('sync returned both halves', len(response.get('pos.order') or []) == 2,
          response)

    env.invalidate_all()
    Order = env['pos.order'].sudo()
    primary = Order.search([('uuid', '=', payload['uuid'])], limit=1)
    sibling = Order.search(
        [('session_id', '=', session.id), ('id', '!=', primary.id)], limit=1)
    check('till order exists', bool(primary))
    check('other company order exists', bool(sibling))
    if not (primary and sibling):
        return

    # ------------------------------------------------------------------
    # The split.
    # ------------------------------------------------------------------
    print('\nthe split:')
    check('till order belongs to the till company', primary.company_id == till,
          primary.company_id.name)
    check('other order belongs to the other company',
          sibling.company_id == other, sibling.company_id.name)
    check('both halves sit in the same session',
          primary.session_id == session and sibling.session_id == session)
    check('till order carries only the till goods',
          set(primary.lines.product_id.ids) == {domestic.id},
          primary.lines.product_id.mapped('name'))
    check('other order carries the shared and foreign goods',
          set(sibling.lines.product_id.ids) == {shared.id, foreign.id},
          sibling.lines.product_id.mapped('name'))
    check('till order totals 100', money(primary.amount_total, 100.0),
          primary.amount_total)
    check('other order totals 150', money(sibling.amount_total, 150.0),
          sibling.amount_total)
    check('frontend split flag set on both',
          primary.vuma_mixed_split and sibling.vuma_mixed_split)

    # ------------------------------------------------------------------
    # Two invoices, each on its own books, each settled.
    # ------------------------------------------------------------------
    print('\nthe invoices:')
    for order, company, amount, journal in (
            (primary, till, 100.0, sale_till),
            (sibling, other, 150.0, sale_other)):
        move = order.account_move
        check('%s invoice exists' % company.name, bool(move))
        if not move:
            continue
        check('%s invoice posted' % company.name, move.state == 'posted',
              move.state)
        check('%s invoice on its own company' % company.name,
              move.company_id == company, move.company_id.name)
        check('%s invoice on its own sale journal' % company.name,
              move.journal_id == journal, move.journal_id.name)
        check('%s invoice totals %s' % (company.name, amount),
              money(move.amount_total, amount), move.amount_total)
        terms = move.line_ids.filtered(
            lambda line: line.display_type == 'payment_term')
        check('%s invoice settled' % company.name,
              bool(terms) and all(terms.mapped('reconciled')),
              [(line.balance, line.reconciled) for line in terms])

    # ------------------------------------------------------------------
    # One tender, split: the other company's half settles from its own
    # cash; the till keeps its own money and the change it handed back.
    # ------------------------------------------------------------------
    print('\nthe money:')
    check('till cash nets 100 after change',
          money(sum(primary.payment_ids.mapped('amount')), 100.0),
          [(p.payment_method_id.name, p.amount) for p in primary.payment_ids])
    check('other company cash is exactly its own total',
          money(sum(sibling.payment_ids.mapped('amount')), 150.0),
          [(p.payment_method_id.name, p.amount) for p in sibling.payment_ids])
    check('other company cash sits on its own tender',
          all(p.company_id == other for p in sibling.payment_ids),
          [p.company_id.name for p in sibling.payment_ids])

    settlement = env['account.payment'].sudo().search([
        ('company_id', '=', other.id),
        ('journal_id', '=', twin.journal_id.id),
    ])
    check('other company invoice settled from its own cash journal',
          money(sum(settlement.mapped('amount')), 150.0),
          [(p.name, p.amount, p.state) for p in settlement])
    check('settlement payments are posted',
          bool(settlement) and all(p.state in ('paid', 'reconciled')
                                   for p in settlement),
          [p.state for p in settlement])

    # ------------------------------------------------------------------
    # A single-company cashier gets a clear refusal, not a crash.
    # ------------------------------------------------------------------
    print('\nrefusing the same basket to a single-company cashier:')
    refused = None
    try:
        restricted_env = api.Environment(
            env.cr, restricted.id,
            dict(env.context, allowed_company_ids=[till.id]))
        refused_payload = make_payload()
        restricted_env['pos.order'].sync_from_ui([refused_payload])
    except Exception as exc:  # noqa: BLE001 - any error is a refusal here
        refused = str(exc)
    check('basket refused with a clear message',
          refused is not None and 'allowed companies' in refused,
          refused or 'no error raised -- the foreign goods went through!')

    # ------------------------------------------------------------------
    # Two slips from one checkout.
    # ------------------------------------------------------------------
    print('\nthe slips:')
    slips = cashier_env['pos.order'].get_vuma_till_slips(primary.id)
    check('two slips from one checkout', len(slips) == 2, len(slips))
    if len(slips) == 2:
        extra0, extra1 = slips[0]['extra_data'], slips[1]['extra_data']
        check('till slip numbered 1', extra0['vuma_slip_number'] == 1,
              extra0['vuma_slip_number'])
        check('other slip numbered 2', extra1['vuma_slip_number'] == 2,
              extra1['vuma_slip_number'])
        check('both slips know they are a pair',
              extra0['vuma_slip_count'] == 2 and extra1['vuma_slip_count'] == 2)
        slip0_products = {line['product_id'] for line in slips[0]['lines']}
        slip1_products = {line['product_id'] for line in slips[1]['lines']}
        check('till slip lists the till goods only',
              slip0_products == {domestic.id}, slip0_products)
        check('other slip lists the other goods only',
              slip1_products == {shared.id, foreign.id}, slip1_products)
        check('combined basket total on both slips',
              '250' in str(extra0['vuma_combined_total'])
              and '250' in str(extra1['vuma_combined_total']),
              (extra0['vuma_combined_total'], extra1['vuma_combined_total']))
        check('slips cross-reference each other',
              extra0['vuma_other_slip_reference'] == sibling.pos_reference
              and extra1['vuma_other_slip_reference'] == primary.pos_reference,
              (extra0['vuma_other_slip_reference'],
               extra1['vuma_other_slip_reference']))

    # ------------------------------------------------------------------
    # The closing screen promises the drawer's real contents: the till's
    # 100 on the statement plus the other company's 150 in hand.
    # ------------------------------------------------------------------
    print('\nthe closing screen:')
    closing = cashier_env['pos.session'].browse(
        session.id).get_closing_control_data()
    cash_details = closing.get('default_cash_details') or {}
    check('drawer promises both companies\' cash (250)',
          money(cash_details.get('amount') or 0.0, 250.0), cash_details)
    check('other company cash promised on top (150)',
          money(cash_details.get('payment_amount') or 0.0, 150.0), cash_details)

    # ------------------------------------------------------------------
    # Close the drawer: 250 physically counted, of which 150 is the other
    # company's -- the statement must only ever see the till's 100.
    # ------------------------------------------------------------------
    print('\nclosing the drawer with 250 counted...')
    cashier_env['pos.session'].browse(session.id).close_session_from_ui(
        {cash_pm.id: 250.0})
    env.invalidate_all()
    session = env['pos.session'].browse(session.id)
    check('session closed', session.state == 'closed', session.state)
    statement = session.bank_statement_id
    check('session statement exists', bool(statement))
    if statement:
        check('statement holds only the till\'s 100',
              money(statement.balance_end_real, 100.0),
              statement.balance_end_real)
        check('statement on the till cash journal',
              statement.journal_id == cash_journal,
              statement.journal_id.name or 'no journal')


try:
    main()
except Exception:  # noqa: BLE001 - report and fail, never crash silently
    traceback.print_exc()
    FAILURES.append('script aborted (see traceback above)')

if FAILURES:
    print('\nE2E FAILED -- %d check(s):' % len(FAILURES))
    for failure in FAILURES:
        print('   - %s' % failure)
    raise SystemExit(1)

print('\nE2E PASSED -- one till, one basket, two invoices, two slips, '
      'drawer closed clean.')
print('(nothing was committed: odoo shell rolls back on exit)')
