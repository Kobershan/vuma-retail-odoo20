# -*- coding: utf-8 -*-
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_retail_ops'


@tagged('post_install', '-at_install', MODULE)
class TestSupplierGroupBoardAndAllocation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.group_a = cls.env['vuma.supplier.group'].create({
            'name': 'SGroup Board A Test', 'code': 'SGBA'})
        cls.group_b = cls.env['vuma.supplier.group'].create({
            'name': 'SGroup Board B Test', 'code': 'SGBB'})
        cls.supplier_one = cls.env['res.partner'].create({
            'name': 'SGroup Supplier One',
            'ref': 'SGROUP-001',
            'email': 'sgroup.one@example.com',
            'phone': '0115551000',
            'city': 'Harare',
            'supplier_rank': 1,
            'vuma_supplier_type': 'direct',
            'vuma_company_id': cls.company.id,
        })
        cls.supplier_two = cls.env['res.partner'].create({
            'name': 'SGroup Supplier Two',
            'ref': 'SGROUP-002',
            'email': 'sgroup.two@example.com',
            'supplier_rank': 1,
            'vuma_supplier_type': 'buying_group',
            'vuma_buying_group_name': 'SGroup Buying Group',
            'vuma_company_id': cls.company.id,
        })

    def test_board_snapshot_and_drag_drop_moves(self):
        snapshot = self.env['vuma.supplier.group'].vuma_group_board_snapshot(
            search='SGROUP-')
        ungrouped_ids = [card['id'] for card in snapshot['ungrouped']]
        self.assertIn(self.supplier_one.id, ungrouped_ids)
        self.assertIn(self.supplier_two.id, ungrouped_ids)
        group_a = next(
            g for g in snapshot['groups'] if g['id'] == self.group_a.id)
        self.assertEqual(group_a['partner_count'], 0)

        # Drop unassigned -> Group A
        result = self.env['vuma.supplier.group'].vuma_group_drop_supplier(
            self.supplier_one.id, self.group_a.id, False)
        self.assertTrue(result['ok'])
        self.assertIn(self.supplier_one, self.group_a.partner_ids)

        snapshot = self.env['vuma.supplier.group'].vuma_group_board_snapshot(
            search='SGROUP-')
        group_a = next(
            g for g in snapshot['groups'] if g['id'] == self.group_a.id)
        self.assertEqual(group_a['partner_count'], 1)
        self.assertEqual(group_a['suppliers'][0]['id'], self.supplier_one.id)
        self.assertNotIn(self.supplier_one.id,
                         [card['id'] for card in snapshot['ungrouped']])

        # Drag Group A -> Group B moves the supplier
        self.env['vuma.supplier.group'].vuma_group_drop_supplier(
            self.supplier_one.id, self.group_b.id, self.group_a.id)
        self.assertNotIn(self.supplier_one, self.group_a.partner_ids)
        self.assertIn(self.supplier_one, self.group_b.partner_ids)

        # Drag Group B -> Unassigned removes from all groups
        self.env['vuma.supplier.group'].vuma_group_drop_supplier(
            self.supplier_one.id, False, self.group_b.id)
        self.assertNotIn(self.supplier_one, self.group_b.partner_ids)
        self.assertFalse(self.supplier_one.vuma_supplier_group_ids)

        # Non-suppliers cannot be dropped in a supplier group
        customer = self.env['res.partner'].create({
            'name': 'SGroup Customer Only',
            'email': 'sgroup.customer@example.com',
            'customer_rank': 1})
        with self.assertRaises(ValidationError):
            self.env['vuma.supplier.group'].vuma_group_drop_supplier(
                customer.id, self.group_a.id, False)

    def test_batch_drag_and_quick_create(self):
        Group = self.env['vuma.supplier.group']
        created = Group.vuma_board_quick_create('SGroup Quick Created')
        self.assertFalse(created['existing'])
        again = Group.vuma_board_quick_create('SGroup Quick Created')
        self.assertTrue(again['existing'])
        self.assertEqual(again['id'], created['id'])
        group_quick = Group.browse(created['id'])
        group_quick.unlink()

        Group.vuma_group_drop_suppliers(
            [self.supplier_one.id, self.supplier_two.id], self.group_a.id)
        self.assertIn(self.supplier_one, self.group_a.partner_ids)
        self.assertIn(self.supplier_two, self.group_a.partner_ids)

        Group.vuma_group_drop_suppliers(
            [self.supplier_one.id, self.supplier_two.id],
            self.group_b.id, self.group_a.id)
        self.assertNotIn(self.supplier_one, self.group_a.partner_ids)
        self.assertIn(self.supplier_one, self.group_b.partner_ids)

        Group.vuma_group_drop_suppliers(
            [self.supplier_one.id, self.supplier_two.id],
            False, self.group_b.id)
        self.assertFalse(self.supplier_one.vuma_supplier_group_ids)
        self.assertFalse(self.supplier_two.vuma_supplier_group_ids)

    def test_allocate_wizard_filters_and_adds_removes(self):
        Wizard = self.env['vuma.supplier.group.allocate.wizard']
        wizard = Wizard.with_context(
            default_group_id=self.group_a.id, default_mode='add').create({})
        wizard.write({
            'filter_company_id': self.company.id,
            'filter_supplier_type': 'direct',
            'filter_text': 'SGROUP-',
        })
        wizard.action_load_candidates()
        self.assertIn(self.supplier_one, wizard.partner_ids)
        self.assertNotIn(self.supplier_two, wizard.partner_ids)
        wizard.action_add_selected()
        self.assertIn(self.supplier_one, self.group_a.partner_ids)

        wizard2 = Wizard.with_context(
            default_group_id=self.group_a.id,
            default_partner_ids=[self.supplier_one.id],
            default_mode='remove',
        ).create({})
        self.assertEqual(wizard2.partner_ids, self.supplier_one)
        wizard2.action_remove_selected()
        self.assertNotIn(self.supplier_one, self.group_a.partner_ids)

        # A customer cannot be allocated to a supplier group.
        customer = self.env['res.partner'].create({
            'name': 'SGroup Wizard Customer',
            'email': 'sgroup.wizard.customer@example.com',
            'customer_rank': 1})
        wizard3 = Wizard.with_context(
            default_group_id=self.group_a.id,
            default_partner_ids=[customer.id], default_mode='add').create({})
        with self.assertRaises(Exception):
            wizard3.action_add_selected()

    def test_group_button_bulk_actions_and_board_exist(self):
        action = self.group_a.action_vuma_allocate_suppliers()
        self.assertEqual(action['res_model'],
                         'vuma.supplier.group.allocate.wizard')
        self.assertEqual(action['context']['default_group_id'], self.group_a.id)

        add_action = self.env.ref(
            'vuma_retail_ops.action_vuma_partner_supplier_group_add')
        remove_action = self.env.ref(
            'vuma_retail_ops.action_vuma_partner_supplier_group_remove')
        self.assertEqual(add_action.binding_model_id.model, 'res.partner')
        self.assertEqual(remove_action.binding_model_id.model, 'res.partner')
        action = add_action.with_context(
            active_model='res.partner', active_ids=[self.supplier_one.id],
        ).run()
        ctx = dict(action['context'], default_group_id=self.group_a.id)
        wizard = self.env[action['res_model']].with_context(**ctx).create({})
        self.assertEqual(wizard.partner_ids, self.supplier_one)
        self.assertEqual(wizard.mode, 'add')
        action = remove_action.with_context(
            active_model='res.partner', active_ids=[self.supplier_one.id],
        ).run()
        ctx = dict(action['context'], default_group_id=self.group_a.id)
        wizard = self.env[action['res_model']].with_context(**ctx).create({})
        self.assertEqual(wizard.partner_ids, self.supplier_one)
        self.assertEqual(wizard.mode, 'remove')
        board_action = self.env.ref(
            'vuma_retail_ops.action_vuma_supplier_group_board')
        self.assertEqual(board_action.tag,
                         'vuma_retail_ops.supplier_group_board')
        self.assertTrue(self.env.ref(
            'vuma_retail_ops.menu_vuma_supplier_group_board'))
        self.assertTrue(self.env.ref(
            'vuma_retail_ops.menu_vuma_supplier_groups'))
        self.assertIn('vuma_supplier_group_ids',
                      self.env['res.partner'].fields_get())
        # Supplier group form has the allocation button and group list view
        # exposes the supplier fields.
        form = self.env['vuma.supplier.group'].get_view(view_type='form')
        self.assertIn('action_vuma_allocate_suppliers',
                      form.get('arch') or '')
        partner_form = self.env['res.partner'].get_view(view_type='form')
        self.assertIn('vuma_supplier_group_ids',
                      partner_form.get('arch') or '')
        partner_list = self.env['res.partner'].get_view(view_type='list')
        self.assertIn('vuma_supplier_group_ids',
                      partner_list.get('arch') or '')
        partner_search = self.env['res.partner'].get_view(view_type='search')
        self.assertIn('vuma_supplier_group_ids',
                      partner_search.get('arch') or '')
        with self.assertRaises(ValidationError):
            self.group_a.write({'discount_percent': 150.0})
