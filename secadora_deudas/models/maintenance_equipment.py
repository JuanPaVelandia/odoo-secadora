# -*- coding: utf-8 -*-
from odoo import fields, models


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    leasing_ids = fields.Many2many(
        'account.loan', 'secadora_deuda_equipo_rel',
        'equipo_id', 'loan_id', string='Leasing',
        groups='account.group_account_readonly',
    )
    # Con sudo: quien usa Mantenimiento no tiene por qué leer los préstamos,
    # pero sí puede saber que el equipo está en leasing.
    leasing_count = fields.Integer(compute='_compute_leasing_count')

    def _compute_leasing_count(self):
        for equipo in self:
            equipo.leasing_count = len(equipo.sudo().leasing_ids)

    def action_ver_leasing(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': 'Leasing',
            'res_model': 'account.loan',
            'domain': [('equipo_ids', 'in', self.ids)],
            'view_mode': 'list,form',
        }
        if len(self.leasing_ids) == 1:
            action.update(view_mode='form', res_id=self.leasing_ids.id)
        return action
