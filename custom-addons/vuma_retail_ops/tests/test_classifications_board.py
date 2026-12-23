# -*- coding: utf-8 -*-
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_retail_ops'


@tagged('post_install', '-at_install', MODULE)
class TestClassificationsBoards(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.product_one = cls.env['product.template'].create({
            'name': 'ClassTest Stock Widget One',
            'default_code': 'CLST-001',
            'type': 'consu',
            'list_price': 10.0,
        })
        cls.product_two = cls.env['product.template'].create({
            'name': 'ClassTest Stock Widget Two',
            'default_code': 'CLST-002',
            'type': 'consu',
            'list_price': 20.0,
        })
        cls.category_one = cls.env['product.category'].create({
            'name': 'ClassTest Category One'})
        cls.category_two = cls.env['product.category'].create({
            'name': 'ClassTest Category Two'})
        cls.department_one = cls.env['vuma.department'].create({
            'name': 'ClassTest Department One'})
        cls.department_two = cls.env['vuma.department'].create({
            'name': 'ClassTest Department Two'})
        cls.stock_group_one = cls.env['vuma.stock.group'].create({
            'name': 'ClassTest Stock Group One'})
        cls.stock_group_two = cls.env['vuma.stock.group'].create({
            'name': 'ClassTest Stock Group Two'})
        cls.debtor_one = cls.env['res.partner'].create({
            'name': 'ClassTest Debtor One', 'ref': 'CLSD-001',
            'email': 'cls.debtor1@example.com', 'customer_rank': 1})
        cls.debtor_two = cls.env['res.partner'].create({
            'name': 'ClassTest Debtor Two', 'ref': 'CLSD-002',
            'email': 'cls.debtor2@example.com', 'customer_rank': 1})
        cls.creditor_one = cls.env['res.partner'].create({
            'name': 'ClassTest Creditor One', 'ref': 'CLSC-001',
            'email': 'cls.creditor1@example.com', 'supplier_rank': 1})
        cls.creditor_two = cls.env['res.partner'].create({
            'name': 'ClassTest Creditor Two', 'ref': 'CLSC-002',
            'email': 'cls.creditor2@example.com', 'supplier_rank': 1})

    # ------------------------------------------------------------------
    # Stock boards
    # ------------------------------------------------------------------
    def test_stock_categories_board_batch_assign_and_create(self):
        Board = self.env['product.category']
        result = Board.vuma_board_assign(
            [self.product_one.id, self.product_two.id], self.category_one.id)
        self.assertTrue(result['ok'])
        self.assertEqual(self.product_one.categ_id, self.category_one)
        self.assertEqual(self.product_two.categ_id, self.category_one)

        snapshot = Board.vuma_board_snapshot(search='ClassTest Stock Widget')
        group = next(g for g in snapshot['groups'] if g['id'] == self.category_one.id)
        self.assertEqual(group['count'], 2)
        self.assertEqual(
            {item['id'] for item in group['items']},
            {self.product_one.id, self.product_two.id})

        # Moving one selected product removes it from the source category.
        Board.vuma_board_assign(
            [self.product_one.id], self.category_two.id, self.category_one.id)
        self.assertEqual(self.product_one.categ_id, self.category_two)
        self.assertEqual(self.product_two.categ_id, self.category_one)

        Board.vuma_board_assign(
            [self.product_two.id], False, self.category_one.id)
        self.assertFalse(self.product_two.categ_id)

        created = Board.vuma_board_quick_create('ClassTest Quick Category')
        self.assertFalse(created['existing'])
        self.assertTrue(self.env['product.category'].browse(created['id']).exists())
        again = Board.vuma_board_quick_create('ClassTest Quick Category')
        self.assertTrue(again['existing'])
        self.assertEqual(again['id'], created['id'])

    def test_stock_departments_board_batch_assign_and_create(self):
        Board = self.env['vuma.department']
        Board.vuma_board_assign(
            [self.product_one.id, self.product_two.id], self.department_one.id)
        self.assertEqual(self.product_one.vuma_department_id, self.department_one)
        self.assertEqual(self.product_two.vuma_department_id, self.department_one)

        snapshot = Board.vuma_board_snapshot(search='ClassTest Stock Widget')
        group = next(g for g in snapshot['groups'] if g['id'] == self.department_one.id)
        self.assertGreaterEqual(group['count'], 2)
        self.assertEqual(
            {item['id'] for item in group['items']},
            {self.product_one.id, self.product_two.id})

        Board.vuma_board_assign(
            [self.product_two.id], self.department_two.id, self.department_one.id)
        self.assertEqual(self.product_two.vuma_department_id, self.department_two)
        self.assertEqual(self.product_one.vuma_department_id, self.department_one)

        Board.vuma_board_assign([self.product_one.id], False, self.department_one.id)
        self.assertFalse(self.product_one.vuma_department_id)

        created = Board.vuma_board_quick_create('ClassTest Quick Department')
        self.assertFalse(created['existing'])
        self.assertTrue(self.env['vuma.department'].browse(created['id']).exists())

    def test_stock_groups_board_batch_assign_move_clear_and_create(self):
        Board = self.env['vuma.stock.group']
        Board.vuma_board_assign(
            [self.product_one.id, self.product_two.id], self.stock_group_one.id)
        self.assertIn(self.stock_group_one, self.product_one.vuma_stock_group_ids)
        self.assertIn(self.stock_group_one, self.product_two.vuma_stock_group_ids)

        # Moving from group one to group two removes group one.
        Board.vuma_board_assign(
            [self.product_one.id], self.stock_group_two.id, self.stock_group_one.id)
        self.assertIn(self.stock_group_two, self.product_one.vuma_stock_group_ids)
        self.assertNotIn(self.stock_group_one, self.product_one.vuma_stock_group_ids)
        self.assertIn(self.stock_group_one, self.product_two.vuma_stock_group_ids)

        # Link without a source adds an additional group.
        Board.vuma_board_assign([self.product_one.id], self.stock_group_one.id)
        self.assertIn(self.stock_group_one, self.product_one.vuma_stock_group_ids)
        self.assertIn(self.stock_group_two, self.product_one.vuma_stock_group_ids)

        snapshot = Board.vuma_board_snapshot(search='ClassTest Stock Widget')
        group_two = next(g for g in snapshot['groups'] if g['id'] == self.stock_group_two.id)
        self.assertEqual(group_two['count'], 1)
        item = group_two['items'][0]
        self.assertEqual(item['id'], self.product_one.id)
        self.assertIn('ClassTest Stock Group One', item['group_names'])

        # Drop on unassigned clears all stock groups.
        Board.vuma_board_assign([self.product_one.id], False, False)
        self.assertFalse(self.product_one.vuma_stock_group_ids)

        created = Board.vuma_board_quick_create('ClassTest Quick Stock Group')
        self.assertFalse(created['existing'])
        self.assertTrue(self.env['vuma.stock.group'].browse(created['id']).exists())

    # ------------------------------------------------------------------
    # Partner classifications
    # ------------------------------------------------------------------
    def test_debtor_category_and_department_boards(self):
        Board = self.env['vuma.partner.classification']
        category = Board.vuma_board_quick_create(
            'ClassTest Debtor Category', 'debtor', 'category')
        self.assertFalse(category['existing'])
        department = Board.vuma_board_quick_create(
            'ClassTest Debtor Department', 'debtor', 'department')
        self.assertFalse(department['existing'])

        Board.vuma_board_assign(
            [self.debtor_one.id, self.debtor_two.id], category['id'],
            False, 'debtor', 'category')
        self.assertIn(category['id'], self.debtor_one.vuma_debtor_category_ids.ids)
        self.assertIn(category['id'], self.debtor_two.vuma_debtor_category_ids.ids)

        snapshot = Board.vuma_board_snapshot(
            search='ClassTest Debtor', scope='debtor', kind='category')
        group = next(g for g in snapshot['groups'] if g['id'] == category['id'])
        self.assertEqual(group['count'], 2)

        Board.vuma_board_assign(
            [self.debtor_one.id, self.debtor_two.id], department['id'],
            False, 'debtor', 'department')
        self.assertIn(department['id'], self.debtor_one.vuma_debtor_department_ids.ids)
        self.assertIn(department['id'], self.debtor_two.vuma_debtor_department_ids.ids)

        # Clearing removes just that classification type.
        Board.vuma_board_assign(
            [self.debtor_two.id], False, department['id'],
            'debtor', 'department')
        self.assertFalse(self.debtor_two.vuma_debtor_department_ids)
        self.assertIn(category['id'], self.debtor_two.vuma_debtor_category_ids.ids)

        with self.assertRaises(ValidationError):
            Board.vuma_board_assign(
                [self.creditor_one.id], category['id'], False,
                'debtor', 'category')

    def test_creditor_group_category_and_department_boards(self):
        Board = self.env['vuma.partner.classification']
        group = Board.vuma_board_quick_create(
            'ClassTest Creditor Group', 'creditor', 'group')
        category = Board.vuma_board_quick_create(
            'ClassTest Creditor Category', 'creditor', 'category')
        department = Board.vuma_board_quick_create(
            'ClassTest Creditor Department', 'creditor', 'department')

        Board.vuma_board_assign(
            [self.creditor_one.id, self.creditor_two.id], group['id'],
            False, 'creditor', 'group')
        self.assertIn(group['id'], self.creditor_one.vuma_creditor_group_ids.ids)
        self.assertIn(group['id'], self.creditor_two.vuma_creditor_group_ids.ids)

        Board.vuma_board_assign(
            [self.creditor_one.id, self.creditor_two.id], category['id'],
            False, 'creditor', 'category')
        Board.vuma_board_assign(
            [self.creditor_one.id, self.creditor_two.id], department['id'],
            False, 'creditor', 'department')
        self.assertIn(category['id'], self.creditor_one.vuma_creditor_category_ids.ids)
        self.assertIn(department['id'], self.creditor_two.vuma_creditor_department_ids.ids)

        snapshot = Board.vuma_board_snapshot(
            search='ClassTest Creditor', scope='creditor', kind='group')
        group_data = next(g for g in snapshot['groups'] if g['id'] == group['id'])
        self.assertEqual(group_data['count'], 2)

        # Remove both selected creditors from all creditor groups.
        Board.vuma_board_assign(
            [self.creditor_one.id, self.creditor_two.id], False, group['id'],
            'creditor', 'group')
        self.assertFalse(self.creditor_one.vuma_creditor_group_ids)
        self.assertFalse(self.creditor_two.vuma_creditor_group_ids)
        self.assertTrue(self.creditor_one.vuma_creditor_category_ids)

        with self.assertRaises(ValidationError):
            Board.vuma_board_assign(
                [self.debtor_one.id], group['id'], False,
                'creditor', 'group')

    def test_customer_group_batch_drag_and_quick_create(self):
        Group = self.env['vuma.customer.group']
        group_a = Group.vuma_board_quick_create('ClassTest Customer Group A')
        group_b = Group.vuma_board_quick_create('ClassTest Customer Group B')
        self.assertFalse(group_a['existing'])
        self.assertFalse(group_b['existing'])

        Group.vuma_group_drop_customers(
            [self.debtor_one.id, self.debtor_two.id], group_a['id'])
        self.assertIn(group_a['id'], self.debtor_one.vuma_customer_group_ids.ids)
        self.assertIn(group_a['id'], self.debtor_two.vuma_customer_group_ids.ids)

        Group.vuma_group_drop_customers(
            [self.debtor_one.id, self.debtor_two.id], group_b['id'], group_a['id'])
        self.assertIn(group_b['id'], self.debtor_one.vuma_customer_group_ids.ids)
        self.assertNotIn(group_a['id'], self.debtor_one.vuma_customer_group_ids.ids)
        self.assertIn(group_b['id'], self.debtor_two.vuma_customer_group_ids.ids)

        Group.vuma_group_drop_customers(
            [self.debtor_one.id, self.debtor_two.id], False, group_b['id'])
        self.assertFalse(self.debtor_one.vuma_customer_group_ids)
        self.assertFalse(self.debtor_two.vuma_customer_group_ids)

        snapshot = Group.vuma_group_board_snapshot(search='ClassTest Debtor')
        self.assertIn('ClassTest Customer Group A',
                      [g['name'] for g in snapshot['groups']])

    def test_board_actions_and_views_exist(self):
        for xmlid, tag in [
            ('vuma_retail_ops.action_vuma_customer_group_board',
             'vuma_retail_ops.customer_group_board'),
            ('vuma_retail_ops.action_vuma_stock_category_board',
             'vuma_retail_ops.stock_category_board'),
            ('vuma_retail_ops.action_vuma_stock_department_board',
             'vuma_retail_ops.stock_department_board'),
            ('vuma_retail_ops.action_vuma_stock_group_board',
             'vuma_retail_ops.stock_group_board'),
            ('vuma_retail_ops.action_vuma_debtor_category_board',
             'vuma_retail_ops.debtor_category_board'),
            ('vuma_retail_ops.action_vuma_debtor_department_board',
             'vuma_retail_ops.debtor_department_board'),
            ('vuma_retail_ops.action_vuma_creditor_group_board',
             'vuma_retail_ops.creditor_group_board'),
            ('vuma_retail_ops.action_vuma_creditor_category_board',
             'vuma_retail_ops.creditor_category_board'),
            ('vuma_retail_ops.action_vuma_creditor_department_board',
             'vuma_retail_ops.creditor_department_board'),
        ]:
            self.assertEqual(self.env.ref(xmlid).tag, tag)
        self.assertIn('vuma_stock_group_ids',
                      self.env['product.template'].fields_get())
        self.assertIn('vuma_debtor_category_ids',
                      self.env['res.partner'].fields_get())
        self.assertIn('vuma_creditor_group_ids',
                      self.env['res.partner'].fields_get())
