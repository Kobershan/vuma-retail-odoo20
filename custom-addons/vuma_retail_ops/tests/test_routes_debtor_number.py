# -*- coding: utf-8 -*-
from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MODULE = 'vuma_retail_ops'


@tagged('post_install', '-at_install', MODULE)
class TestCustomerAreasRoutesAndDebtorNumber(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.team_one = cls.env['crm.team'].create({
            'name': 'Route Team One', 'company_id': cls.company.id})
        cls.team_two = cls.env['crm.team'].create({
            'name': 'Route Team Two', 'company_id': cls.company.id})
        group_user = cls.env.ref('base.group_user')
        cls.rep_one = cls.env['res.users'].create({
            'name': 'Route Rep One', 'login': 'route_rep_one_test',
            'group_ids': [Command.set([group_user.id])],
            'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
        })
        cls.rep_two = cls.env['res.users'].create({
            'name': 'Route Rep Two', 'login': 'route_rep_two_test',
            'group_ids': [Command.set([group_user.id])],
            'company_id': cls.company.id, 'company_ids': [Command.set([cls.company.id])],
        })
        cls.team_one.user_id = cls.rep_one
        cls.team_two.user_id = cls.rep_two
        cls.area = cls.env['vuma.route.area'].create({
            'name': 'Harare North Test Zone', 'town': 'Harare',
        })
        cls.route = cls.env['vuma.route'].create({
            'name': 'Route 12 - CBD Test', 'area_id': cls.area.id,
            'company_id': cls.company.id, 'team_id': cls.team_one.id,
        })

    def test_route_assignment_copies_area_team_and_rep(self):
        partner = self.env['res.partner'].create({
            'name': 'Route Test Customer',
            'email': 'route.test.customer@example.com',
            'customer_rank': 1,
            'vuma_route_id': self.route.id,
        })
        self.assertEqual(partner.vuma_area_id, self.area)
        self.assertEqual(partner.vuma_team_id, self.team_one)
        self.assertEqual(partner.user_id, self.rep_one)

        # Changing the team/rep once on the route updates every customer.
        self.route.write({'team_id': self.team_two.id, 'user_id': self.rep_two.id})
        partner.invalidate_recordset()
        self.assertEqual(partner.vuma_team_id, self.team_two)
        self.assertEqual(partner.user_id, self.rep_two)

        # Quotations inherit the route team and route salesperson.
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'company_id': self.company.id,
        })
        self.assertEqual(order.team_id, self.team_two)
        self.assertEqual(order.user_id, self.rep_two)

    def test_team_leader_is_default_rep_when_route_has_no_rep(self):
        route = self.env['vuma.route'].create({
            'name': 'Route 13 - Team Only Test',
            'area_id': self.area.id,
            'company_id': self.company.id,
            'team_id': self.team_one.id,
        })
        self.assertEqual(route.user_id, self.rep_one)
        partner = self.env['res.partner'].create({
            'name': 'Team Only Customer',
            'email': 'team.only.customer@example.com',
            'customer_rank': 1,
            'vuma_route_id': route.id,
        })
        self.assertEqual(partner.vuma_team_id, self.team_one)
        self.assertEqual(partner.user_id, self.rep_one)

        # Removing the route clears area/team but keeps the customer record.
        partner.write({'vuma_route_id': False})
        self.assertFalse(partner.vuma_route_id)
        self.assertFalse(partner.vuma_area_id)
        self.assertFalse(partner.vuma_team_id)

    def test_debtor_number_quick_search(self):
        partner = self.env['res.partner'].create({
            'name': 'Zulu Trading Account',
            'ref': 'ACC-7788',
            'email': 'zulu.trading@example.com',
            'customer_rank': 1,
        })
        results = self.env['res.partner'].with_context(
            res_partner_search_mode='customer').name_search(name='ACC-7788')
        ids = [item[0] for item in results]
        self.assertIn(partner.id, ids)
        # The account-number match is put ahead of ordinary name matches.
        self.assertEqual(ids[0], partner.id)

    def test_customer_groups_remain_account_groups(self):
        group = self.env['vuma.customer.group'].create({
            'name': 'Multi Store Account Group Test',
        })
        partner = self.env['res.partner'].create({
            'name': 'Grouped Route Customer',
            'email': 'grouped.route@example.com',
            'customer_rank': 1,
            'vuma_route_id': self.route.id,
        })
        partner.write({'vuma_customer_group_ids': [Command.link(group.id)]})
        self.assertIn(group, partner.vuma_customer_group_ids)
        self.assertEqual(partner.vuma_route_id, self.route)
        self.assertEqual(partner.vuma_area_id, self.area)
