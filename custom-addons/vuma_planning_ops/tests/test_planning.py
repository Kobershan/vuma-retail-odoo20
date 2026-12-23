# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'vuma_planning_ops')
class TestPlanningOps(TransactionCase):

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.company.id)], limit=1)
        self.stock_loc = self.warehouse.lot_stock_id
        self.product = self.env['product.product'].create({
            'name': 'Planning Product', 'type': 'consu', 'is_storable': True,
            'list_price': 100.0, 'standard_price': 40.0,
        })
        self.out_type = self.env['stock.picking.type'].search([
            ('code', '=', 'outgoing'), ('warehouse_id', '=', self.warehouse.id)], limit=1)
        self.customer_loc = self.env.ref('stock.stock_location_customers')

    def _ship(self, product, qty):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.out_type.id,
            'location_id': self.stock_loc.id,
            'location_dest_id': self.customer_loc.id,
            'move_ids': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': qty,
                'uom_id': product.uom_id.id,
                'location_id': self.stock_loc.id,
                'location_dest_id': self.customer_loc.id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_loc, qty)
        picking.action_assign()
        move = picking.move_ids
        if move.move_line_ids:
            move.move_line_ids.write({'quantity': qty})
        else:
            move.quantity = qty
        move.picked = True
        picking.with_context(vuma_skip_pod=True).button_validate()
        return picking

    def test_demand_forecast(self):
        self._ship(self.product, 30.0)
        today = fields.Date.context_today(self)
        forecast = self.env['vuma.demand.forecast'].create({
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'date_from': today + timedelta(days=1),
            'date_to': today + timedelta(days=31),
            'lookback_days': 90,
            'method': 'average',
        })
        forecast.action_compute()
        self.assertEqual(forecast.state, 'computed')
        line = forecast.line_ids.filtered(lambda l: l.product_id == self.product)
        self.assertTrue(line)
        self.assertGreater(line.forecast_qty, 0.0)
        forecast.action_approve()
        self.assertEqual(forecast.state, 'approved')

    def test_replenishment_purchase(self):
        supplier = self.env['res.partner'].create({'name': 'Planning Supplier'})
        self.env['product.supplierinfo'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'partner_id': supplier.id,
            'price': 40.0,
            'delay': 5,
        })
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.product.id,
            'warehouse_id': self.warehouse.id,
            'location_id': self.stock_loc.id,
            'product_min_qty': 5.0,
            'product_max_qty': 20.0,
        })
        self.env['stock.quant']._update_available_quantity(
            self.product, self.stock_loc, 2.0)
        run = self.env['vuma.replenishment.run'].create({
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'run_type': 'purchase',
        })
        run.action_propose()
        self.assertEqual(run.state, 'proposed')
        line = run.line_ids.filtered(lambda l: l.product_id == self.product)
        self.assertTrue(line)
        self.assertGreater(line.suggested_qty, 0.0)
        run.action_approve()
        run.action_create_orders()
        self.assertEqual(run.state, 'ordered')
        self.assertTrue(line.purchase_order_id)

    def test_repack_order(self):
        output = self.env['product.product'].create({
            'name': 'Single Pack', 'type': 'consu', 'is_storable': True,
            'standard_price': 5.0,
        })
        self.env['stock.quant']._update_available_quantity(
            self.product, self.stock_loc, 10.0)
        order = self.env['vuma.repack.order'].create({
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'source_location_id': self.stock_loc.id,
            'dest_location_id': self.stock_loc.id,
            'source_product_id': self.product.id,
            'source_qty': 10.0,
            'output_product_id': output.id,
            'expected_output_qty': 8.0,
            'packaging_cost': 10.0,
            'labour_cost': 20.0,
        })
        self.assertAlmostEqual(order.unit_cost, 30.0 / 8.0, places=2)
        order.action_done()
        self.assertEqual(order.state, 'done')
        self.assertEqual(order.actual_output_qty, 8.0)
        self.assertEqual(order.loss_qty, 2.0)
        self.assertEqual(len(order.move_ids), 2)
        self.assertTrue(all(m.state == 'done' for m in order.move_ids))

    def test_putaway_and_ageing(self):
        bin_loc = self.env['stock.location'].create({
            'name': 'A1-B1', 'usage': 'internal',
            'location_id': self.stock_loc.id, 'vuma_zone': 'A',
            'vuma_bin': 'B1',
        })
        self.env['vuma.putaway.rule'].create({
            'name': 'Planning product bin',
            'company_id': self.company.id,
            'product_id': self.product.id,
            'location_id': self.stock_loc.id,
            'dest_location_id': bin_loc.id,
        })
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.out_type.id,
            'location_id': self.stock_loc.id,
            'location_dest_id': self.stock_loc.id,
            'move_ids': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 1.0, 'uom_id': self.product.uom_id.id,
                'location_id': self.stock_loc.id,
                'location_dest_id': self.stock_loc.id,
            })],
        })
        wizard = self.env['vuma.putaway.wizard'].create({'picking_id': picking.id})
        wizard.action_suggest()
        self.assertEqual(len(wizard.line_ids), 1)
        self.assertEqual(wizard.line_ids.suggested_location_id, bin_loc)
        wizard.action_apply()
        self.assertEqual(picking.move_ids.location_dest_id, bin_loc)

        self.env['stock.quant']._update_available_quantity(
            self.product, bin_loc, 5.0)
        ageing = self.env['vuma.stock.ageing'].search([
            ('product_id', '=', self.product.id)])
        self.assertTrue(ageing)

    def test_fleet_cost_and_expiry(self):
        from datetime import date, timedelta
        brand = self.env['fleet.vehicle.model.brand'].create({'name': 'Test Brand'})
        model = self.env['fleet.vehicle.model'].create({
            'name': 'Test Truck', 'brand_id': brand.id})
        vehicle = self.env['fleet.vehicle'].create({
            'model_id': model.id, 'license_plate': 'TEST-ERP-1'})
        cost = self.env['vuma.fleet.cost'].create({
            'name': 'Licence renewal',
            'vehicle_id': vehicle.id,
            'cost_type': 'licence',
            'amount': 850.0,
            'expiry_date': date.today() + timedelta(days=10),
        })
        cost.action_confirm()
        self.assertEqual(cost.state, 'confirmed')
        count = self.env['vuma.fleet.cost']._cron_vehicle_expiry_alerts()
        self.assertGreaterEqual(count, 1)

    def test_route_optimisation_and_pallet(self):
        p1 = self.env['res.partner'].create({
            'name': 'Far', 'vuma_route_latitude': -26.10,
            'vuma_route_longitude': 28.05})
        p2 = self.env['res.partner'].create({
            'name': 'Near', 'vuma_route_latitude': -26.20,
            'vuma_route_longitude': 28.04})
        plan = self.env['vuma.route.plan'].create({
            'company_id': self.company.id,
            'user_id': self.env.user.id,
            'vuma_depot_latitude': -26.204,
            'vuma_depot_longitude': 28.047,
            'stop_ids': [
                (0, 0, {'partner_id': p1.id, 'sequence': 10}),
                (0, 0, {'partner_id': p2.id, 'sequence': 20}),
            ],
        })
        plan.action_optimise_stops()
        stops = plan.stop_ids.sorted('sequence')
        # p2 is closer to the depot and should come first.
        self.assertEqual(stops[0].partner_id, p2)
        self.assertGreater(plan.vuma_total_distance_km, 0.0)

        package = self.env['stock.package'].create({
            'name': 'PALLET-001', 'vuma_pallet_code': 'LPN-001'})
        package.action_close_pallet()
        self.assertEqual(package.vuma_pallet_state, 'closed')
        package.action_ship_pallet()
        self.assertEqual(package.vuma_pallet_state, 'shipped')
