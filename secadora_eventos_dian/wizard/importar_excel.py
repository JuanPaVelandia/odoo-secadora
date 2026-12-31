# -*- coding: utf-8 -*-
import base64
from datetime import datetime
from io import BytesIO

from odoo import _, fields, models
from odoo.exceptions import UserError

COLUMNAS = ['Tipo de documento', 'CUFE/CUDE', 'Folio', 'Prefijo', 'Forma de Pago', 'Fecha Emisión',
            'NIT Emisor', 'Nombre Emisor', 'NIT Receptor', 'Total', 'Grupo']


class DianImportar(models.TransientModel):
    _name = 'secadora.dian.importar'
    _description = 'Cargar el Excel de la DIAN'

    company_id = fields.Many2one('res.company', 'Empresa', required=True, default=lambda s: s.env.company)
    archivo = fields.Binary(required=True)
    nombre = fields.Char()

    def action_importar(self):
        self.ensure_one()
        import openpyxl
        try:
            hoja = openpyxl.load_workbook(BytesIO(base64.b64decode(self.archivo)), data_only=True).worksheets[0]
        except Exception as e:
            raise UserError(_('No se pudo leer el archivo como Excel: %s', e)) from e
        filas = hoja.iter_rows(values_only=True)
        titulos = [str(c or '').strip() for c in next(filas, [])]
        faltan = [c for c in COLUMNAS if c not in titulos]
        if faltan:
            raise UserError(_('No parece el Excel de la DIAN. Faltan columnas: %s', ', '.join(faltan)))
        pos = {c: titulos.index(c) for c in COLUMNAS}
        nit = self.company_id.partner_id.vat_co
        Doc = self.env['secadora.dian.documento']
        existentes = {d.cufe: d for d in Doc.search([('company_id', '=', self.company_id.id)])}
        nuevos, vistos = [], set()
        for fila in filas:
            f = {c: str(fila[i]).strip() if fila[i] is not None else '' for c, i in pos.items()}
            tipo = ('factura' if f['Tipo de documento'].startswith('Factura electr')
                    else 'nc' if f['Tipo de documento'].startswith('Nota de cr') else False)
            cufe = f['CUFE/CUDE'].lower()
            if not tipo or f['Grupo'] != 'Recibido' or not cufe or cufe in vistos or cufe in existentes:
                continue
            if f['NIT Receptor'] != nit:
                raise UserError(_('El Excel es del NIT %(a)s y la empresa elegida tiene el %(b)s.',
                                  a=f['NIT Receptor'], b=nit))
            vistos.add(cufe)
            nuevos.append({
                'company_id': self.company_id.id, 'tipo': tipo, 'cufe': cufe,
                'numero': f['Prefijo'] + f['Folio'],
                'fecha': datetime.strptime(f['Fecha Emisión'][:10], '%d-%m-%Y').date(),
                'nit': f['NIT Emisor'], 'proveedor': f['Nombre Emisor'],
                'total': float(f['Total'] or 0),
                'forma_pago': f['Forma de Pago'] if f['Forma de Pago'] in ('1', '2') else False,
            })
        Doc.create(nuevos)
        accion = self.env['ir.actions.act_window']._for_xml_id('secadora_eventos_dian.action_documento')
        return dict(accion, context={'search_default_falta': 1, 'search_default_credito': 1})
