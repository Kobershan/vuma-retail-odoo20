# -*- coding: utf-8 -*-
"""Customer Settings: the settings screen and the logo it puts on documents.

The screen is a second form view of the customer's own ``res.partner`` record,
so most of what is checked here is the action that opens it and the view it
opens.  The rest of the feature is the logo: it has to survive being uploaded
and has to come out the other end on the invoice and the statement.
"""
import base64
from io import BytesIO

from lxml import etree
from PIL import Image as PILImage

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools.image import image_data_uri

# The size stamped on every customer logo block.  Nothing else in the codebase
# uses it, so it marks the block's presence on a rendered document without
# depending on how the image itself happens to encode.
LOGO_STYLE = 'max-height: 1.6cm'


def _small_png():
    """A tiny red PNG, encoded the way the image widget sends it.

    Odoo's binary fields take base64 as a ``str`` -- the shape a JSON-RPC
    payload gives them -- and reject raw ``bytes``.
    """
    buffer = BytesIO()
    PILImage.new('RGB', (40, 20), (200, 30, 30)).save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode()


@tagged('post_install', '-at_install')
class VumaCustomerSettingsTest(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env['product.product'].create({
            'name': 'Customer Settings Test Product',
            'type': 'service',
            'list_price': 100.0,
            'taxes_id': [Command.clear()],
        })
        cls.customer = cls.env['res.partner'].create({
            'name': 'Settings Test Customer',
            'customer_rank': 1,
            'email': 'accounts@settings.test',
            'phone': '0110000000',
            'street': '1 Test Street',
            'city': 'Johannesburg',
        })

    def _make_invoice(self):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.customer.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_line_ids': [Command.create({
                'product_id': self.product.id,
                'name': self.product.name,
                'quantity': 1.0,
                'price_unit': 100.0,
                'tax_ids': [Command.clear()],
            })],
        })
        invoice.action_post()
        return invoice

    def _render(self, report_xmlid, records):
        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            report_xmlid, records.ids)
        return html.decode()

    def _combined_partner_form(self):
        view = self.env.ref('base.view_partner_form')
        return etree.tostring(
            view._get_combined_arch(), encoding='unicode')

    # ------------------------------------------------------- the settings page

    def test_the_customer_page_offers_the_settings_button(self):
        self.assertIn(
            'action_vuma_open_settings', self._combined_partner_form())

    def test_the_action_opens_the_settings_form(self):
        action = self.customer.action_vuma_open_settings()
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['res_model'], 'res.partner')
        self.assertEqual(action['res_id'], self.customer.id)
        self.assertEqual(action['view_mode'], 'form')
        self.assertEqual(len(action['views']), 1)
        view_id, view_type = action['views'][0]
        self.assertEqual(view_type, 'form')
        self.assertEqual(
            self.env['ir.ui.view'].browse(view_id),
            self.env.ref('vuma_retail_ops.view_partner_form_vuma_settings'))

    def test_the_settings_form_holds_every_editable_field(self):
        arch = self.env.ref(
            'vuma_retail_ops.view_partner_form_vuma_settings').arch_db
        for field_name in (
            'name', 'street', 'street2', 'city', 'zip', 'state_id',
            'country_id', 'vat', 'email', 'phone', 'website', 'ref',
            'vuma_trading_times', 'vuma_document_logo',
        ):
            with self.subTest(field=field_name):
                self.assertIn('name="%s"' % field_name, arch)

    def test_the_settings_form_does_not_hijack_the_customer_form(self):
        """Every other action must still open the normal partner form."""
        settings = self.env.ref(
            'vuma_retail_ops.view_partner_form_vuma_settings')
        standard = self.env.ref('base.view_partner_form')
        self.assertGreater(settings.priority, standard.priority)

    def test_the_settings_action_only_works_on_one_partner(self):
        partners = self.customer | self.env['res.partner'].create({
            'name': 'Second Settings Customer',
            'customer_rank': 1,
            'email': 'second@settings.test',
        })
        with self.assertRaises(ValueError):
            partners.action_vuma_open_settings()

    # ------------------------------------------------------------ what it saves

    def test_trading_times_are_saved_on_the_customer(self):
        self.customer.write({
            'vuma_trading_times': 'Mon-Fri 08:00-17:00, Sat 08:00-13:00',
        })
        self.customer.invalidate_recordset(['vuma_trading_times'])
        self.assertEqual(
            self.customer.vuma_trading_times,
            'Mon-Fri 08:00-17:00, Sat 08:00-13:00')

    def test_the_logo_is_stored_as_an_attachment(self):
        self.customer.vuma_document_logo = _small_png()
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'res.partner'),
            ('res_field', '=', 'vuma_document_logo'),
            ('res_id', '=', self.customer.id),
        ])
        self.assertEqual(len(attachment), 1)
        self.assertEqual(attachment.mimetype, 'image/png')

    def test_the_logo_round_trips_through_the_database(self):
        self.customer.vuma_document_logo = _small_png()
        self.customer.invalidate_recordset(['vuma_document_logo'])
        self.assertTrue(self.customer.vuma_document_logo)
        self.assertEqual(self.customer.vuma_document_logo.mimetype, 'image/png')

    def test_something_that_is_not_an_image_is_refused(self):
        with self.assertRaises(UserError):
            self.customer.vuma_document_logo = base64.b64encode(
                b'this is definitely not an image').decode()

    # ------------------------------------------------------------- on documents

    def test_the_invoice_prints_the_customer_logo(self):
        invoice = self._make_invoice()
        self.assertNotIn(LOGO_STYLE, self._render('account.account_invoices',
                                                  invoice))

        self.customer.vuma_document_logo = _small_png()
        html = self._render('account.account_invoices', invoice)
        self.assertIn(LOGO_STYLE, html)
        self.assertIn(image_data_uri(self.customer.vuma_document_logo), html)
        self.assertIn('alt="%s"' % self.customer.name, html)

    def test_the_statement_prints_the_customer_logo(self):
        today = fields.Date.context_today(self.customer)
        wizard = self.env['vuma.statement.wizard'].create({
            'partner_id': self.customer.id,
            'date_from': today.replace(day=1),
            'date_to': today,
            'company_ids': [Command.set(self.env.company.ids)],
        })
        report_xmlid = 'vuma_retail_ops.action_report_debtor_statement'
        self.assertNotIn(LOGO_STYLE, self._render(report_xmlid, wizard))

        self.customer.vuma_document_logo = _small_png()
        html = self._render(report_xmlid, wizard)
        self.assertIn(LOGO_STYLE, html)
        self.assertIn(image_data_uri(self.customer.vuma_document_logo), html)
