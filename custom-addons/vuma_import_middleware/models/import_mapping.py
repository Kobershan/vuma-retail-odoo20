# -*- coding: utf-8 -*-
"""Saved source-ERP mapping profiles.

A profile remembers which source columns of, say, Arch map onto which of our
targets, plus the full header signature of the file it was built from.  The
next upload from that ERP matches on coverage of the signature, so a new
customer only ever needs one mapping created by hand.
"""
import json
import time

from odoo import Command, api, fields, models

from ..utils import transform


class VumaImportProfile(models.Model):
    _name = 'vuma.import.profile'
    _description = 'Saved source-to-target column mapping'
    _order = 'last_used_at desc, name'

    name = fields.Char(required=True)
    source_system = fields.Char(
        string='Source system',
        help='ERP/POS the export comes from, e.g. Arch.')
    schema_type = fields.Selection(
        [('product', 'Products'), ('debtor', 'Debtors'), ('creditor', 'Creditors')],
        required=True, default='product')
    header_signature = fields.Text(
        string='Header signature',
        help='JSON list of normalised headers this mapping was built from; '
             'used to recognise the next upload from the same system.')
    line_ids = fields.One2many(
        'vuma.import.profile.line', 'profile_id', string='Column mappings')
    last_used_at = fields.Datetime(readonly=True)
    use_count = fields.Integer(default=0, readonly=True)

    _name_uniq = models.Constraint(
        'unique(name, schema_type)',
        'A mapping with this name already exists for this data set.')

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    def signature_list(self):
        self.ensure_one()
        try:
            data = json.loads(self.header_signature or '[]')
        except ValueError:
            return []
        return data if isinstance(data, list) else []

    def as_profile_dict(self):
        """Plain dict for the pure-python matching helpers."""
        self.ensure_one()
        last_used = 0.0
        if self.last_used_at:
            last_used = time.mktime(self.last_used_at.timetuple())
        return {
            'id': self.id,
            'name': self.name,
            'source_system': self.source_system or '',
            'signature': self.signature_list(),
            'lines': [(line.source_header, line.target_key)
                      for line in self.line_ids],
            'last_used': last_used,
        }

    # ------------------------------------------------------------------ #
    # Create / replace
    # ------------------------------------------------------------------ #

    @api.model
    def upsert_from(self, name, schema_type, source_system, headers,
                    column_mappings):
        """Create or replace the mapping called *name* for *schema_type*."""
        signature = [transform.normalize(header) for header in headers]
        ordered = [
            (source, target) for source, target in column_mappings.items()
            if target
        ]
        vals = {
            'name': name,
            'schema_type': schema_type,
            'source_system': source_system or False,
            'header_signature': json.dumps(signature),
            'line_ids': [Command.clear()] + [
                Command.create({
                    'source_header': source,
                    'target_key': target,
                    'sequence': 10 * (index + 1),
                })
                for index, (source, target) in enumerate(ordered)
            ],
        }
        profile = self.search(
            [('name', '=', name), ('schema_type', '=', schema_type)],
            limit=1)
        if profile:
            profile.write(vals)
            return profile
        return self.create(vals)


class VumaImportProfileLine(models.Model):
    _name = 'vuma.import.profile.line'
    _description = 'Column mapping line'
    _order = 'sequence, id'

    profile_id = fields.Many2one(
        'vuma.import.profile', required=True, ondelete='cascade')
    source_header = fields.Char(required=True)
    target_key = fields.Char(required=True)
    sequence = fields.Integer(default=10)
