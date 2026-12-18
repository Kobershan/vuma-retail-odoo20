import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from odoo import fields, http
from odoo.http import Response, request


def _json(data, status=200):
    def default(value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        return str(value)
    return Response(
        json.dumps(data, default=default, ensure_ascii=False),
        status=status,
        content_type='application/json; charset=utf-8',
        headers=[('Cache-Control', 'no-store')],
    )


def _money(value):
    return round(float(value or 0.0), 2)


class VumaBagistoDashboard(http.Controller):
    """Single Vuma store dashboard with all charts and click-through data."""

    # ------------------------------------------------------------- helpers
    def _parse_dates(self, start, end):
        today = fields.Date.context_today(request.env.user)
        try:
            date_from = fields.Date.to_date(start) if start else today.replace(day=1)
        except Exception:
            date_from = today.replace(day=1)
        try:
            date_to = fields.Date.to_date(end) if end else today
        except Exception:
            date_to = today
        if date_to < date_from:
            date_from, date_to = date_to, date_from
        if (date_to - date_from).days > 366:
            date_from = date_to - timedelta(days=366)
        return date_from, date_to

    def _company_ids(self):
        return request.env.companies.ids or [request.env.company.id]

    def _orders(self, start, end, company_ids):
        dt_from = datetime.combine(start, time.min)
        dt_to = datetime.combine(end + timedelta(days=1), time.min)
        return request.env['sale.order'].search([
            ('company_id', 'in', company_ids),
            ('date_order', '>=', dt_from),
            ('date_order', '<', dt_to),
            ('state', '=', 'sale'),
        ])

    def _stats_for_day(self, day, company_ids):
        orders = self._orders(day, day, company_ids)
        return {
            'sales': sum(orders.mapped('amount_total')),
            'orders': len(orders),
            'customers': len(set(orders.mapped('partner_id').ids)),
        }

    def _progress(self, current, previous):
        if previous:
            return ((current - previous) / abs(previous)) * 100.0
        return 100.0 if current > 0 else 0.0

    def _threshold(self):
        return int(request.env['ir.config_parameter'].sudo().get_str(
            'vuma.dashboard.stock_threshold', '10') or '10')

    def _stock_products(self):
        return request.env['product.product'].search([
            ('sale_ok', '=', True),
            ('is_storable', '=', True),
        ])

    def _build_chart(self, orders, start, end):
        days = (end - start).days + 1
        if days <= 62:
            keys = []
            cursor = start
            while cursor <= end:
                keys.append(cursor)
                cursor += timedelta(days=1)
            grouped = defaultdict(float)
            for order in orders:
                grouped[order.date_order.date()] += order.amount_total or 0.0
            return {
                'granularity': 'day',
                'labels': [key.strftime('%d %b') for key in keys],
                'values': [round(grouped.get(key, 0.0), 2) for key in keys],
                'keys': [key.isoformat() for key in keys],
            }
        keys = []
        cursor = start.replace(day=1)
        while cursor <= end:
            keys.append(cursor)
            if cursor.month == 12:
                cursor = cursor.replace(year=cursor.year + 1, month=1)
            else:
                cursor = cursor.replace(month=cursor.month + 1)
        grouped = defaultdict(float)
        for order in orders:
            grouped[order.date_order.date().replace(day=1)] += order.amount_total or 0.0
        return {
            'granularity': 'month',
            'labels': [key.strftime('%b %Y') for key in keys],
            'values': [round(grouped.get(key, 0.0), 2) for key in keys],
            'keys': [key.isoformat() for key in keys],
        }

    def _sales_lines(self, orders):
        if not orders:
            return request.env['sale.order.line'].browse()
        return request.env['sale.order.line'].search([
            ('order_id', 'in', orders.ids),
            ('product_id', '!=', False),
            ('display_type', '=', False),
        ])

    def _category_chart(self, lines):
        grouped = defaultdict(float)
        names = {}
        for line in lines:
            category = line.product_id.categ_id
            key = str(category.id or 0)
            grouped[key] += line.price_total or 0.0
            names[key] = category.complete_name or category.name or 'Uncategorised'
        items = sorted(grouped.items(), key=lambda item: item[1], reverse=True)
        top = items[:7]
        if len(items) > 7:
            top.append(('other', sum(value for _, value in items[7:])))
            names['other'] = 'Other'
        return {
            'labels': [names.get(key, 'Uncategorised') for key, _ in top],
            'values': [round(value, 2) for _, value in top],
            'keys': [key for key, _ in top],
        }

    def _salesperson_chart(self, orders):
        grouped = defaultdict(float)
        names = {}
        for order in orders:
            user = order.user_id
            key = str(user.id or 0)
            grouped[key] += order.amount_total or 0.0
            names[key] = user.name or 'Unassigned'
        items = sorted(grouped.items(), key=lambda item: item[1], reverse=True)[:10]
        return {
            'labels': [names.get(key, 'Unassigned') for key, _ in items],
            'values': [round(value, 2) for _, value in items],
            'keys': [key for key, _ in items],
        }

    def _stock_health_chart(self, threshold):
        counts = {'out': 0, 'low': 0, 'healthy': 0}
        for product in self._stock_products():
            qty = product.qty_available
            if qty <= 0:
                counts['out'] += 1
            elif qty <= threshold:
                counts['low'] += 1
            else:
                counts['healthy'] += 1
        return {
            'labels': ['Out of Stock', 'Low Stock', 'Healthy'],
            'values': [counts['out'], counts['low'], counts['healthy']],
            'keys': ['out', 'low', 'healthy'],
        }

    def _payload(self, start, end):
        company_ids = self._company_ids()
        company = request.env.company
        currency = company.currency_id
        orders = self._orders(start, end, company_ids)
        total_sales = sum(orders.mapped('amount_total'))
        total_orders = len(orders)
        customer_ids = set(orders.mapped('partner_id').ids)
        total_customers = len(customer_ids)
        average_sale = total_sales / total_orders if total_orders else 0.0

        invoices = request.env['account.move'].search([
            ('company_id', 'in', company_ids),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('payment_state', 'not in', ('paid', 'in_payment', 'reversed')),
            ('amount_residual', '>', 0),
            ('invoice_date', '<=', end),
        ])
        unpaid_amount = sum(invoices.mapped('amount_residual'))
        unpaid_count = len(invoices)

        today = fields.Date.context_today(request.env.user)
        yesterday = today - timedelta(days=1)
        today_stats = self._stats_for_day(today, company_ids)
        yesterday_stats = self._stats_for_day(yesterday, company_ids)
        today_detail = {
            'date': today.isoformat(),
            'sales': round(today_stats['sales'], 2),
            'sales_progress': round(self._progress(
                today_stats['sales'], yesterday_stats['sales']), 2),
            'orders': today_stats['orders'],
            'orders_progress': round(self._progress(
                today_stats['orders'], yesterday_stats['orders']), 2),
            'customers': today_stats['customers'],
            'customers_progress': round(self._progress(
                today_stats['customers'], yesterday_stats['customers']), 2),
        }

        recent_orders = []
        for order in orders.sorted(lambda o: (o.date_order, o.id), reverse=True)[:8]:
            recent_orders.append({
                'id': order.id,
                'name': order.name,
                'customer': order.partner_id.display_name or 'Walk-in customer',
                'amount': order.amount_total,
                'state': order.state,
                'date': order.date_order,
            })

        lines = self._sales_lines(orders)
        product_map = {}
        for line in lines:
            key = line.product_id.id
            entry = product_map.setdefault(key, {
                'id': key,
                'name': line.product_id.display_name,
                'sku': line.product_id.default_code or '',
                'qty': 0.0,
                'revenue': 0.0,
                'price': line.product_id.lst_price,
                'image_url': '/web/image/product.product/%s/image_128' % key,
            })
            entry['qty'] += line.product_uom_qty or 0.0
            entry['revenue'] += line.price_total or 0.0
        top_products = sorted(
            product_map.values(), key=lambda item: (item['revenue'], item['qty']),
            reverse=True)[:8]

        customer_map = {}
        for order in orders:
            partner = order.partner_id
            if not partner:
                continue
            entry = customer_map.setdefault(partner.id, {
                'id': partner.id,
                'name': partner.display_name,
                'email': partner.email or '',
                'orders': 0,
                'revenue': 0.0,
            })
            entry['orders'] += 1
            entry['revenue'] += order.amount_total or 0.0
        top_customers = sorted(
            customer_map.values(), key=lambda item: (item['revenue'], item['orders']),
            reverse=True)[:8]

        threshold = self._threshold()
        low_products = sorted(
            self._stock_products().filtered(lambda p: p.qty_available <= threshold),
            key=lambda p: (p.qty_available, p.display_name),
        )[:10]
        low_stock = []
        for product in low_products:
            low_stock.append({
                'id': product.id,
                'name': product.display_name,
                'sku': product.default_code or '',
                'qty': product.qty_available,
                'threshold': threshold,
                'price': product.lst_price,
                'image_url': '/web/image/product.product/%s/image_128' % product.id,
            })

        return {
            'ok': True,
            'generated_at': fields.Datetime.now(),
            'start': start,
            'end': end,
            'currency': {
                'symbol': currency.symbol,
                'position': currency.position,
                'decimal_places': currency.decimal_places,
            },
            'company': company.name,
            'overall': {
                'total_sales': round(total_sales, 2),
                'total_orders': total_orders,
                'total_customers': total_customers,
                'average_sale': round(average_sale, 2),
                'unpaid_invoices': unpaid_count,
                'unpaid_amount': round(unpaid_amount, 2),
            },
            'today': today_detail,
            'chart': self._build_chart(orders, start, end),
            'category_chart': self._category_chart(lines),
            'salesperson_chart': self._salesperson_chart(orders),
            'stock_health': self._stock_health_chart(threshold),
            'recent_orders': recent_orders,
            'top_products': top_products,
            'top_customers': top_customers,
            'low_stock': low_stock,
            'stock_threshold': threshold,
        }

    # ------------------------------------------------------------- details
    def _order_rows(self, orders):
        rows = []
        for order in orders.sorted(lambda o: (o.date_order, o.id), reverse=True):
            rows.append({
                'Order': order.name,
                'Customer': order.partner_id.display_name or 'Walk-in customer',
                'Salesperson': order.user_id.name or 'Unassigned',
                'Date': order.date_order,
                'Total': _money(order.amount_total),
            })
        return rows

    def _details(self, kind, start, end, key=None, product_id=None,
                 categ_id=None, user_id=None, partner_id=None):
        company_ids = self._company_ids()
        if kind in ('today_sales', 'today_orders', 'today_customers'):
            today = fields.Date.context_today(request.env.user)
            start = end = today
        orders = self._orders(start, end, company_ids)
        currency = request.env.company.currency_id
        title = 'Details'
        columns = []
        rows = []

        if kind in ('orders', 'sales', 'today_sales', 'today_orders', 'average_sale'):
            title = 'Orders'
            if key:
                if len(key) == 7:
                    orders = orders.filtered(
                        lambda o: o.date_order.strftime('%Y-%m') == key)
                else:
                    orders = orders.filtered(
                        lambda o: o.date_order.date().isoformat() == key)
            if user_id:
                orders = orders.filtered(lambda o: str(o.user_id.id or 0) == str(user_id))
            if partner_id:
                orders = orders.filtered(lambda o: o.partner_id.id == int(partner_id))
            if product_id or categ_id:
                lines = self._sales_lines(orders)
                if product_id:
                    lines = lines.filtered(
                        lambda l: l.product_id.id == int(product_id))
                if categ_id:
                    lines = lines.filtered(
                        lambda l: l.product_id.categ_id.id == int(categ_id))
                orders = lines.mapped('order_id')
            columns = [
                {'key': 'Order', 'label': 'Order'},
                {'key': 'Customer', 'label': 'Customer'},
                {'key': 'Salesperson', 'label': 'Salesperson'},
                {'key': 'Date', 'label': 'Date', 'date': True},
                {'key': 'Total', 'label': 'Total', 'money': True, 'align': 'right'},
            ]
            rows = self._order_rows(orders)
        elif kind in ('customers', 'today_customers'):
            title = 'Customers'
            if kind == 'today_customers':
                today = fields.Date.context_today(request.env.user)
                orders = orders.filtered(lambda o: o.date_order.date() == today)
            grouped = {}
            for order in orders:
                partner = order.partner_id
                if not partner:
                    continue
                entry = grouped.setdefault(partner.id, {
                    'Customer': partner.display_name,
                    'Email': partner.email or '',
                    'Orders': 0,
                    'Revenue': 0.0,
                })
                entry['Orders'] += 1
                entry['Revenue'] += order.amount_total or 0.0
            columns = [
                {'key': 'Customer', 'label': 'Customer'},
                {'key': 'Email', 'label': 'Email'},
                {'key': 'Orders', 'label': 'Orders', 'align': 'right'},
                {'key': 'Revenue', 'label': 'Revenue', 'money': True, 'align': 'right'},
            ]
            rows = sorted(grouped.values(), key=lambda r: r['Revenue'], reverse=True)
        elif kind == 'unpaid':
            title = 'Unpaid Customer Invoices'
            invoices = request.env['account.move'].search([
                ('company_id', 'in', company_ids),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('payment_state', 'not in', ('paid', 'in_payment', 'reversed')),
                ('amount_residual', '>', 0),
                ('invoice_date', '<=', end),
            ], order='invoice_date_due asc, id desc')
            columns = [
                {'key': 'Invoice', 'label': 'Invoice'},
                {'key': 'Customer', 'label': 'Customer'},
                {'key': 'Date', 'label': 'Invoice Date', 'date': True},
                {'key': 'Due', 'label': 'Due Date', 'date': True},
                {'key': 'Status', 'label': 'Status'},
                {'key': 'Residual', 'label': 'Outstanding', 'money': True, 'align': 'right'},
            ]
            rows = [{
                'Invoice': inv.name,
                'Customer': inv.partner_id.display_name or '',
                'Date': inv.invoice_date,
                'Due': inv.invoice_date_due,
                'Status': dict(inv._fields['payment_state'].selection).get(
                    inv.payment_state, inv.payment_state or ''),
                'Residual': _money(inv.amount_residual),
            } for inv in invoices]
        elif kind in ('product', 'category', 'salesperson'):
            lines = self._sales_lines(orders)
            if kind == 'product':
                title = 'Product Sales Lines'
                if key:
                    lines = lines.filtered(lambda l: str(l.product_id.id) == str(key))
            elif kind == 'category':
                title = 'Category Sales Lines'
                if key and key != 'other':
                    lines = lines.filtered(
                        lambda l: str(l.product_id.categ_id.id or 0) == str(key))
                elif key == 'other':
                    chart_keys = set(self._category_chart(lines)['keys'])
                    lines = lines.filtered(
                        lambda l: str(l.product_id.categ_id.id or 0) not in chart_keys)
            else:
                title = 'Salesperson Orders'
                if key:
                    orders = orders.filtered(
                        lambda o: str(o.user_id.id or 0) == str(key))
                columns = [
                    {'key': 'Order', 'label': 'Order'},
                    {'key': 'Customer', 'label': 'Customer'},
                    {'key': 'Date', 'label': 'Date', 'date': True},
                    {'key': 'Total', 'label': 'Total', 'money': True, 'align': 'right'},
                ]
                rows = self._order_rows(orders)
            if kind in ('product', 'category'):
                columns = [
                    {'key': 'Order', 'label': 'Order'},
                    {'key': 'Customer', 'label': 'Customer'},
                    {'key': 'Product', 'label': 'Product'},
                    {'key': 'Date', 'label': 'Date', 'date': True},
                    {'key': 'Qty', 'label': 'Qty', 'align': 'right'},
                    {'key': 'Revenue', 'label': 'Revenue', 'money': True, 'align': 'right'},
                ]
                rows = [{
                    'Order': line.order_id.name,
                    'Customer': line.order_id.partner_id.display_name or 'Walk-in customer',
                    'Product': line.product_id.display_name,
                    'Date': line.order_id.date_order,
                    'Qty': line.product_uom_qty,
                    'Revenue': _money(line.price_total),
                } for line in lines.sorted(
                    key=lambda l: (l.order_id.date_order, l.id), reverse=True)]
        elif kind == 'stock_health':
            title = 'Stock Health'
            threshold = self._threshold()
            status = key or 'low'
            label_map = {'out': 'Out of Stock', 'low': 'Low Stock', 'healthy': 'Healthy'}
            title = '%s Products' % label_map.get(status, 'Stock')
            products = []
            for product in self._stock_products():
                qty = product.qty_available
                bucket = 'out' if qty <= 0 else ('low' if qty <= threshold else 'healthy')
                if bucket == status:
                    products.append(product)
            products = sorted(products, key=lambda p: (p.qty_available, p.display_name))
            columns = [
                {'key': 'Product', 'label': 'Product'},
                {'key': 'SKU', 'label': 'SKU'},
                {'key': 'OnHand', 'label': 'On Hand', 'align': 'right'},
                {'key': 'Threshold', 'label': 'Threshold', 'align': 'right'},
                {'key': 'Price', 'label': 'Price', 'money': True, 'align': 'right'},
            ]
            rows = [{
                'Product': p.display_name,
                'SKU': p.default_code or '',
                'OnHand': p.qty_available,
                'Threshold': threshold,
                'Price': _money(p.lst_price),
            } for p in products]
        elif kind in ('low_stock', 'stock'):
            title = 'Low Stock Products'
            threshold = self._threshold()
            if key:
                product = request.env['product.product'].browse(int(key))
                title = 'Stock by Location — %s' % product.display_name
                quants = request.env['stock.quant'].search([
                    ('product_id', '=', product.id),
                    ('location_id.usage', '=', 'internal'),
                ])
                columns = [
                    {'key': 'Location', 'label': 'Location'},
                    {'key': 'Quantity', 'label': 'Quantity', 'align': 'right'},
                ]
                rows = [{
                    'Location': quant.location_id.complete_name,
                    'Quantity': quant.quantity,
                } for quant in quants]
            else:
                products = sorted(
                    self._stock_products().filtered(
                        lambda p: p.qty_available <= threshold),
                    key=lambda p: (p.qty_available, p.display_name))[:100]
                columns = [
                    {'key': 'Product', 'label': 'Product'},
                    {'key': 'SKU', 'label': 'SKU'},
                    {'key': 'OnHand', 'label': 'On Hand', 'align': 'right'},
                    {'key': 'Threshold', 'label': 'Threshold', 'align': 'right'},
                    {'key': 'Price', 'label': 'Price', 'money': True, 'align': 'right'},
                ]
                rows = [{
                    'Product': p.display_name,
                    'SKU': p.default_code or '',
                    'OnHand': p.qty_available,
                    'Threshold': threshold,
                    'Price': _money(p.lst_price),
                } for p in products]
        else:
            columns = [{'key': 'Message', 'label': 'Message'}]
            rows = [{'Message': 'No data source for this selection.'}]

        return {
            'ok': True,
            'title': title,
            'columns': columns,
            'rows': rows,
            'count': len(rows),
            'currency': {
                'symbol': currency.symbol,
                'position': currency.position,
                'decimal_places': currency.decimal_places,
            },
        }

    # -------------------------------------------------------------- routes
    @http.route('/vuma/dashboard', type='http', auth='user', website=True, sitemap=False)
    def vuma_bagisto_dashboard(self, **kw):
        today = fields.Date.context_today(request.env.user)
        return request.render('vuma_store_dashboard.bagisto_dashboard_page', {
            'title': 'Vuma Dashboard',
            'user': request.env.user,
            'company': request.env.company,
            'start': today.replace(day=1).isoformat(),
            'end': today.isoformat(),
        })

    @http.route('/vuma/dashboard/data', type='http', auth='user', website=True,
                methods=['GET'], sitemap=False)
    def vuma_bagisto_dashboard_data(self, start=None, end=None, **kw):
        date_from, date_to = self._parse_dates(start, end)
        return _json(self._payload(date_from, date_to))

    @http.route('/vuma/dashboard/details', type='http', auth='user', website=True,
                methods=['GET'], sitemap=False)
    def vuma_bagisto_dashboard_details(self, kind=None, start=None, end=None,
                                       key=None, product_id=None, categ_id=None,
                                       user_id=None, partner_id=None, **kw):
        date_from, date_to = self._parse_dates(start, end)
        return _json(self._details(
            kind, date_from, date_to, key=key, product_id=product_id,
            categ_id=categ_id, user_id=user_id, partner_id=partner_id))
