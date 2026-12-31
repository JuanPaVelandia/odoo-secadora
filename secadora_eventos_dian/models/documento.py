# -*- coding: utf-8 -*-
from odoo import api, fields, models


class DianDocumento(models.Model):
    """Fila del Excel de la DIAN (facturas y notas crédito recibidas)."""
    _name = 'secadora.dian.documento'
    _description = 'Documento recibido según la DIAN'
    _order = 'fecha desc, id desc'
    _rec_name = 'numero'

    company_id = fields.Many2one('res.company', 'Empresa', required=True, index=True)
    tipo = fields.Selection([('factura', 'Factura'), ('nc', 'Nota crédito')], required=True)
    cufe = fields.Char('CUFE/CUDE', required=True, index=True)
    numero = fields.Char('Número')
    fecha = fields.Date()
    nit = fields.Char('NIT')
    proveedor = fields.Char()
    total = fields.Float(digits=(16, 2))
    forma_pago = fields.Selection([('1', 'Contado'), ('2', 'Crédito')])
    ref_consultada = fields.Boolean('Referencia consultada')
    ref_cufe = fields.Char('CUFE de la factura afectada', index=True)
    ref_numero = fields.Char('Factura afectada')
    move_id = fields.Many2one('account.move', 'Factura en Odoo', compute='_compute_move')
    falta = fields.Boolean('Falta en Odoo', compute='_compute_move', search='_search_falta')

    _cufe_uniq = models.Constraint('unique(company_id, cufe)', 'El documento ya existe.')

    @api.depends('cufe', 'company_id')
    def _compute_move(self):
        for d in self:
            d.move_id = self.env['account.move'].search([
                ('company_id', '=', d.company_id.id), ('state', '=', 'posted'),
                ('move_type', 'in', ('in_invoice', 'in_refund')),
                ('cufe_cuds_other_system', '=ilike', d.cufe)], limit=1)
            d.falta = not d.move_id

    def _search_falta(self, operator, value):
        self.env['account.move'].flush_model(['cufe_cuds_other_system', 'state', 'company_id'])
        self.flush_model()
        self.env.cr.execute("""
            SELECT d.id FROM secadora_dian_documento d WHERE NOT EXISTS (
                SELECT 1 FROM account_move m WHERE m.company_id = d.company_id
                   AND m.state = 'posted' AND lower(m.cufe_cuds_other_system) = d.cufe)""")
        ids = [r[0] for r in self.env.cr.fetchall()]
        falta = value if not isinstance(value, (list, tuple, set)) and not hasattr(value, '__iter__') else True in value
        if operator in ('!=', 'not in'):
            falta = not falta
        return [('id', 'in' if falta else 'not in', ids)]

    def _consultar_referencia(self):
        """Busca en el XML de la nota crédito a qué factura afecta."""
        for d in self:
            root = self.env['account.move']._ev_dian_xml(d.cufe, d.company_id)
            refs = root.findall('{*}BillingReference/{*}InvoiceDocumentReference')
            ref = refs[0] if refs else None
            cufe = (ref.findtext('{*}UUID') or '').strip().lower() if ref is not None else ''
            d.write({
                'ref_consultada': True,
                'ref_cufe': cufe or False,
                'ref_numero': (ref.findtext('{*}ID') or '').strip() if ref is not None else False,
            })
            if cufe:
                self.env['account.move'].search([
                    ('company_id', '=', d.company_id.id), ('move_type', '=', 'in_invoice'),
                    ('cufe_cuds_other_system', '=ilike', cufe)])._ev_dian_clasificar()
