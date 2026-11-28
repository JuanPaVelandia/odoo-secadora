# -*- coding: utf-8 -*-

from odoo import models, fields
from odoo.exceptions import UserError


class SecadoraPrepararCosecha(models.TransientModel):
    """Crea de una vez las siembras de una cosecha nueva.

    Casi todos los lotes se siembran igual que la vez pasada: se copian las
    áreas de una cosecha anterior (o el área de referencia) y después se
    corrigen en la lista solo los que cambiaron.
    """
    _name = 'secadora.preparar.cosecha'
    _description = 'Preparar las Siembras de una Cosecha'

    cosecha_id = fields.Many2one(
        'account.analytic.account',
        string='Cosecha a preparar',
        required=True,
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha(),
    )
    cosecha_origen_id = fields.Many2one(
        'account.analytic.account',
        string='Copiar áreas de',
        domain=lambda self: self.env['account.analytic.account']._secadora_dominio_cosecha(),
        help='Cosecha de la que se copian los lotes y sus hectáreas. Vacío: '
             'todos los lotes activos con su área de referencia.',
    )
    finca_ids = fields.Many2many(
        'secadora.lugar',
        string='Fincas',
        domain=[('tipo', '=', 'finca')],
        help='Vacío: todas.',
    )

    def action_preparar(self):
        self.ensure_one()
        if self.cosecha_origen_id == self.cosecha_id:
            raise UserError('La cosecha de origen debe ser distinta de la que se prepara.')
        Siembra = self.env['secadora.lote.siembra']
        dominio_finca = [('finca_id', 'in', self.finca_ids.ids)] if self.finca_ids else []

        if self.cosecha_origen_id:
            origen = Siembra.search(
                [('cosecha_id', '=', self.cosecha_origen_id.id), ('lote_id.active', '=', True)]
                + dominio_finca)
            areas = {s.lote_id: s.hectareas for s in origen}
        else:
            lotes = self.env['secadora.lote'].search(
                [('finca_id.tipo', '=', 'finca')] + dominio_finca)
            areas = {lote: lote._hectareas_referencia() for lote in lotes}

        ya = Siembra.search([('cosecha_id', '=', self.cosecha_id.id)]).lote_id
        Siembra.create([
            {'lote_id': lote.id, 'cosecha_id': self.cosecha_id.id, 'hectareas': hectareas}
            for lote, hectareas in areas.items() if lote not in ya
        ])

        action = self.env['ir.actions.act_window']._for_xml_id(
            'secadora_maestros.action_secadora_lote_siembra')
        action['domain'] = [('cosecha_id', '=', self.cosecha_id.id)] + dominio_finca
        action['context'] = {
            'default_cosecha_id': self.cosecha_id.id,
            'search_default_group_finca': 1,
            'lote_con_finca': True,
        }
        action['name'] = 'Siembras · %s' % self.cosecha_id.name
        return action
