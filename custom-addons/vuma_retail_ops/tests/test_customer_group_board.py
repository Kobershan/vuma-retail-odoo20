# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_retail_ops'


@tagged('post_install', '-at_install', MODULE)
class TestCustomerGroupBoardAndAllocation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.area = cls.env['vuma.route.area'].create({
            'name': 'Group Board Test Area', 'town': 'Harare'})
        cls.route = cls.env['vuma.route'].create({
            'name': 'Group Board Test Route', 'area_id': cls.area.id,
            'company_id': cls.company.id})
        cls.group_a = cls.env['vuma.customer.group'].create({
            'name': 'Board Group A Test', 'code': 'BGA'})
        cls.group_b = cls.env['vuma.customer.group'].create({
            'name': 'Board Group B Test', 'code': 'BGB'})
        cls.customer_one = cls.env['res.partner'].create({
            'name': 'Board Customer One',
            'ref': 'BOARD-001',
            'email': 'board.one@example.com',
            'customer_rank': 1,
            'vuma_route_id': cls.route.id,
            'vuma_company_id': cls.company.id,
        })
        cls.customer_two = cls.env['res.partner'].create({
            'name': 'Board Customer Two',
            'ref': 'BOARD-002',
            'email': 'board.two@example.com',
            'customer_rank': 1,
            'vuma_company_id': cls.company.id,
        })

    def test_board_snapshot_and_drag_drop_moves(self):
        snapshot = self.env['vuma.customer.group'].vuma_group_board_snapshot(search='BOARD-')
        ungrouped_ids = [card['id'] for card in snapshot['ungrouped']]
        self.assertIn(self.customer_one.id, ungrouped_ids)
        self.assertIn(self.customer_two.id, ungrouped_ids)
        group_a = next(g for g in snapshot['groups'] if g['id'] == self.group_a.id)
        self.assertEqual(group_a['partner_count'], 0)

        # Drop unassigned -> Group A
        result = self.env['vuma.customer.group'].vuma_group_drop_customer(
            self.customer_one.id, self.group_a.id, False)
        self.assertTrue(result['ok'])
        self.assertIn(self.customer_one, self.group_a.partner_ids)

        snapshot = self.env['vuma.customer.group'].vuma_group_board_snapshot(search='BOARD-')
        group_a = next(g for g in snapshot['groups'] if g['id'] == self.group_a.id)
        self.assertEqual(group_a['partner_count'], 1)
        self.assertEqual(group_a['customers'][0]['id'], self.customer_one.id)
        self.assertNotIn(self.customer_one.id,
                         [card['id'] for card in snapshot['ungrouped']])

        # Drag Group A -> Group B moves the customer
        self.env['vuma.customer.group'].vuma_group_drop_customer(
            self.customer_one.id, self.group_b.id, self.group_a.id)
        self.assertNotIn(self.customer_one, self.group_a.partner_ids)
        self.assertIn(self.customer_one, self.group_b.partner_ids)

        # Drag Group B -> Unassigned removes from all groups
        self.env['vuma.customer.group'].vuma_group_drop_customer(
            self.customer_one.id, False, self.group_b.id)
        self.assertNotIn(self.customer_one, self.group_b.partner_ids)
        self.assertFalse(self.customer_one.vuma_customer_group_ids)

        # Non-customers cannot be dropped in a group
        supplier = self.env['res.partner'].create({
            'name': 'Board Supplier Only', 'email': 'board.supplier@example.com',
            'supplier_rank': 1})
        with self.assertRaises(ValidationError):
            self.env['vuma.customer.group'].vuma_group_drop_customer(
                supplier.id, self.group_a.id, False)

    def test_allocate_wizard_filters_and_adds_removes(self):
        Wizard = self.env['vuma.customer.group.allocate.wizard']
        wizard = Wizard.with_context(
            default_group_id=self.group_a.id, default_mode='add').create({})
        # Filter by area/route/company and text, then load candidates
        wizard.write({
            'filter_area_id': self.area.id,
            'filter_route_id': self.route.id,
            'filter_company_id': self.company.id,
            'filter_text': 'BOARD-',
        })
        wizard.action_load_candidates()
        self.assertIn(self.customer_one, wizard.partner_ids)
        self.assertNotIn(self.customer_two, wizard.partner_ids)
        wizard.action_add_selected()
        self.assertIn(self.customer_one, self.group_a.partner_ids)

        # Bulk remove selected customers from the group
        wizard2 = Wizard.with_context(
            default_group_id=self.group_a.id,
            default_partner_ids=[self.customer_one.id],
            default_mode='remove',
        ).create({})
        self.assertEqual(wizard2.partner_ids, self.customer_one)
        wizard2.action_remove_selected()
        self.assertNotIn(self.customer_one, self.group_a.partner_ids)

    def test_group_button_and_bulk_actions_exist(self):
        action = self.group_a.action_vuma_allocate_customers()
        self.assertEqual(action['res_model'], 'vuma.customer.group.allocate.wizard')
        self.assertEqual(action['context']['default_group_id'], self.group_a.id)

        add_action = self.env.ref('vuma_retail_ops.action_vuma_partner_group_add')
        remove_action = self.env.ref('vuma_retail_ops.action_vuma_partner_group_remove')
        self.assertEqual(add_action.binding_model_id.model, 'res.partner')
        self.assertEqual(remove_action.binding_model_id.model, 'res.partner')
        # Running the bulk server action opens the wizard with selected customers preloaded.
        action = add_action.with_context(
            active_model='res.partner', active_ids=[self.customer_one.id],
        ).run()
        ctx = dict(action['context'], default_group_id=self.group_a.id)
        wizard = self.env[action['res_model']].with_context(**ctx).create({})
        self.assertEqual(wizard.partner_ids, self.customer_one)
        self.assertEqual(wizard.mode, 'add')
        action = remove_action.with_context(
            active_model='res.partner', active_ids=[self.customer_one.id],
        ).run()
        ctx = dict(action['context'], default_group_id=self.group_a.id)
        wizard = self.env[action['res_model']].with_context(**ctx).create({})
        self.assertEqual(wizard.partner_ids, self.customer_one)
        self.assertEqual(wizard.mode, 'remove')
        board_action = self.env.ref('vuma_retail_ops.action_vuma_customer_group_board')
        self.assertEqual(board_action.tag, 'vuma_retail_ops.customer_group_board')
        self.assertTrue(self.env.ref('vuma_retail_ops.menu_vuma_customer_group_board'))
