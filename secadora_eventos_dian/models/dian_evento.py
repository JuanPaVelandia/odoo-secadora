# -*- coding: utf-8 -*-
from odoo import models


class DianApplicationResponse(models.Model):
    _inherit = 'dian.application.response'

    def _ev_es_compra(self):
        self.ensure_one()
        return self.move_id.move_type in ('in_invoice', 'in_refund')

    def _validate_required_data(self):
        # Con firmante configurado no hacen falta los datos del usuario (el cron es OdooBot).
        if self._ev_es_compra() and self.company_id._ev_dian_firmante_listo():
            return
        return super()._validate_required_data()

    def _collect_all_dian_data(self):
        data = super()._collect_all_dian_data()
        c = self.company_id
        if self._ev_es_compra() and c._ev_dian_firmante_listo():
            p = c.ev_dian_firmante_id
            data.update({
                'PersonSchemeID': p.dv or '',
                'PersonSchemeName': p.l10n_latam_identification_type_id.dian_code,
                'PersonID': p.vat_co,
                'PersonFirstName': self._escape_xml(c.ev_dian_nombres),
                'PersonFamilyName': self._escape_xml(c.ev_dian_apellidos),
                'PersonJobTitle': self._escape_xml(c.ev_dian_cargo),
            })
        return data

    def _create_dian_document_record(self, dian_constants, response):
        # El original guarda el id del evento como si fuera el de una factura: apuntaba a
        # una factura ajena y, si ese id no existe, revertía un evento ya aprobado.
        return self.env['dian.document']

    def _send_from_invoice_context(self):
        # En compras mandaría al proveedor el correo de nuestra factura interna.
        if self._ev_es_compra():
            return
        return super()._send_from_invoice_context()
