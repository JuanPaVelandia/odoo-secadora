# -*- coding: utf-8 -*-
import base64
import logging
import time
from datetime import timedelta

from lxml import etree

from odoo import _, api, fields, models, modules
from odoo.exceptions import UserError
from odoo.addons.l10n_co_e_invoice.models import xml_utils

_logger = logging.getLogger(__name__)

TIPOS_FACTURA = ('01', '02', '03', '04')
MAX_INTENTOS = 3
ESTADOS = [
    ('consultar', 'Por consultar'),
    ('no_aplica', 'No aplica (contado)'),
    ('nota_credito', 'Tiene nota crédito'),
    ('excluida', 'Excluida'),
    ('pendiente', 'Sin acuse'),
    ('acuse', 'Con acuse'),
    ('recibo', 'Con recibo del bien'),
    ('aceptada', 'Aceptada'),
    ('reclamada', 'Reclamada'),
    ('error', 'Con error'),
]


class AccountMove(models.Model):
    _inherit = 'account.move'

    ev_dian_estado = fields.Selection(ESTADOS, 'Estado eventos DIAN', copy=False, index=True, readonly=True)
    ev_dian_forma_pago = fields.Selection(
        [('1', 'Contado'), ('2', 'Crédito')], 'Forma de pago DIAN', copy=False, readonly=True)
    ev_dian_numero = fields.Char('Número según DIAN', copy=False, readonly=True)
    ev_dian_emisor_nit = fields.Char(copy=False, readonly=True)
    ev_dian_emisor_dv = fields.Char(copy=False, readonly=True)
    ev_dian_emisor_nombre = fields.Char(copy=False, readonly=True)
    ev_dian_cuadrada = fields.Boolean('Eventos cuadrados con la DIAN', copy=False, readonly=True)
    ev_dian_aceptar = fields.Boolean('Aceptación solicitada', copy=False, readonly=True)
    ev_dian_excluir = fields.Boolean('Excluir de eventos DIAN', copy=False, readonly=True)
    ev_dian_error = fields.Char('Último error DIAN', copy=False, readonly=True)
    ev_dian_intentos = fields.Integer(copy=False, readonly=True)
    ev_dian_siguiente = fields.Datetime('Reintentar después de', copy=False, readonly=True)

    # ---------------------------------------------------------------- consultas (solo lectura)
    @api.model
    def _ev_dian_soap(self, servicio, plantilla, cufe, company):
        r = xml_utils._build_and_send_request(
            company, payload={'track_id': cufe, 'soap_body_template': plantilla},
            service=servicio, company=company)
        if r['status_code'] != 200:
            raise UserError(_('La DIAN no respondió (%s).', r['status_code']))
        return etree.fromstring(r['response'].encode())

    @api.model
    def _ev_dian_adjunto(self, root, etiqueta):
        for nodo in root.iter('{*}' + etiqueta):
            if nodo.text and nodo.text.strip():
                return etree.fromstring(base64.b64decode(nodo.text))
        return None

    @api.model
    def _ev_dian_xml(self, cufe, company):
        root = self._ev_dian_soap('GetXmlByDocumentKey', 'l10n_co_e_invoice.get_xml', cufe, company)
        xml = self._ev_dian_adjunto(root, 'XmlBytesBase64')
        if xml is None:
            raise UserError(_('La DIAN no entregó el XML del documento.'))
        return xml

    def _ev_dian_leer_factura(self):
        self.ensure_one()
        xml = self._ev_dian_xml(self.cufe_cuds_other_system.strip(), self.company_id)
        nit = xml.find('{*}AccountingCustomerParty//{*}PartyTaxScheme/{*}CompanyID')
        nit = (nit.text or '').strip() if nit is not None else ''
        tipo = (xml.findtext('{*}InvoiceTypeCode') or '').strip()
        if tipo in TIPOS_FACTURA and nit != (self.company_id.partner_id.vat_co or ''):
            raise UserError(_('La factura está a nombre del NIT %s, no de esta empresa.', nit or '?'))
        emisor = xml.find('{*}AccountingSupplierParty//{*}PartyTaxScheme')
        eid = emisor.find('{*}CompanyID') if emisor is not None else None
        formas = {(n.text or '').strip() for n in xml.findall('{*}PaymentMeans/{*}ID')}
        self.write({
            'ev_dian_forma_pago': '2' if tipo in TIPOS_FACTURA and '2' in formas else '1',
            'ev_dian_numero': (xml.findtext('{*}ID') or '').strip(),
            'ev_dian_emisor_nit': (eid.text or '').strip() if eid is not None else False,
            'ev_dian_emisor_dv': eid.get('schemeID') if eid is not None else False,
            'ev_dian_emisor_nombre': emisor.findtext('{*}RegistrationName') if emisor is not None else False,
        })

    def _ev_dian_cuadrar(self):
        """Trae a Odoo los eventos que la DIAN ya tiene de esta factura."""
        self.ensure_one()
        root = self._ev_dian_soap(
            'GetStatusEvent', 'secadora_eventos_dian.get_status_event',
            self.cufe_cuds_other_system.strip(), self.company_id)
        codigo = root.findtext('.//{*}StatusCode')
        if codigo not in ('00', '67'):  # 67 = sin eventos asociados
            raise UserError(_('Consulta de eventos: %s', root.findtext('.//{*}StatusDescription') or codigo))
        xml = self._ev_dian_adjunto(root, 'XmlBase64Bytes') if codigo == '00' else None
        Evento = self.env['dian.application.response']
        for doc in (xml.findall('{*}DocumentResponse') if xml is not None else []):
            code = doc.findtext('{*}Response/{*}ResponseCode')
            if code not in dict(Evento._fields['response_code'].selection) or self._has_success_event(code):
                continue
            numero = doc.findtext('{*}DocumentReference/{*}ID') or '/'
            cude = doc.findtext('{*}DocumentReference/{*}UUID')
            vals = {
                'status': 'exitoso', 'state_dian_document': 'exitoso', 'was_recovered': True,
                'recovery_date': fields.Datetime.now(), 'send_email': False,
                'response_message_dian': _('Evento recuperado de la DIAN.'),
            }
            evento = self.event_ids.filtered(lambda e: e.name == numero and e.response_code == code)
            if evento:
                evento[:1].write(vals)
            else:
                evento = Evento.create(dict(
                    vals, name=numero, response_code=code, move_id=self.id,
                    company_id=self.company_id.id, doc_adq=self.ev_dian_emisor_nit,
                    document_referenced=self.ev_dian_numero or self.ref,
                    invoice_cufe=self.cufe_cuds_other_system))
                evento.cude = cude
        self.ev_dian_cuadrada = True

    # ---------------------------------------------------------------- clasificación
    def _ev_dian_con_nota_credito(self):
        self.ensure_one()
        if self.env['account.move'].search_count([
                ('reversed_entry_id', '=', self.id), ('state', '=', 'posted')], limit=1):
            return True
        cufe = (self.cufe_cuds_other_system or '').strip().lower()
        return bool(cufe and self.env['secadora.dian.documento'].search_count([
            ('company_id', '=', self.company_id.id), ('tipo', '=', 'nc'), ('ref_cufe', '=', cufe)], limit=1))

    def _ev_dian_clasificar(self):
        for m in self:
            hechos = set(m.event_ids.filtered(lambda e: e.status == 'exitoso').mapped('response_code'))
            if m.ev_dian_excluir:
                estado = 'excluida'
            elif not m.ev_dian_forma_pago:
                estado = 'error' if m.ev_dian_intentos >= MAX_INTENTOS else 'consultar'
            elif m.ev_dian_forma_pago == '1':
                estado = 'no_aplica'
            elif hechos & {'033', '034'}:
                estado = 'aceptada'
            elif '031' in hechos:
                estado = 'reclamada'
            elif m._ev_dian_con_nota_credito():
                estado = 'nota_credito'
            elif m.ev_dian_intentos >= MAX_INTENTOS:
                estado = 'error'
            else:
                estado = 'recibo' if '032' in hechos else 'acuse' if '030' in hechos else 'pendiente'
            if m.ev_dian_estado != estado:
                m.ev_dian_estado = estado

    # ---------------------------------------------------------------- envío
    def _ev_dian_commit(self):
        # Un evento aprobado por la DIAN no se puede revertir: se guarda de inmediato.
        if not modules.module.current_test:
            self.env.cr.commit()

    def _ev_dian_rollback(self):
        if not modules.module.current_test:
            self.env.cr.rollback()

    def _ev_dian_enviar(self, code):
        """Envía un evento. Devuelve True solo si la DIAN lo aprobó."""
        self.ensure_one()
        evento = self.env['dian.application.response'].with_context(
            from_invoice=True, send_email=False
        ).generate_from_invoice(self.id, code, {'send_email': False, 'send_now': False})
        evento.write({
            'document_referenced': self.ev_dian_numero or evento.document_referenced,
            'doc_adq': self.ev_dian_emisor_nit or evento.doc_adq,
            'invoice_receiver_vat': self.ev_dian_emisor_nit or evento.invoice_receiver_vat,
            'invoice_receiver_dv': self.ev_dian_emisor_dv or evento.invoice_receiver_dv,
            'invoice_receiver_name': self.ev_dian_emisor_nombre or evento.invoice_receiver_name,
        })
        # Si algo falla de aquí en adelante, la próxima pasada pregunta primero a la DIAN.
        self.ev_dian_cuadrada = False
        self._ev_dian_commit()
        evento.action_send_dian()
        ok = evento.status == 'exitoso'
        if ok:
            self.ev_dian_cuadrada = True
        self._ev_dian_commit()
        if not ok:
            texto = ' '.join(etree.HTML(str(evento.response_message_dian or 'Sin respuesta')).itertext())
            raise UserError(' '.join(texto.split())[:400])
        return ok

    def _ev_dian_procesar(self):
        """Lleva la factura hasta donde corresponda. Devuelve True si no hubo error."""
        self.ensure_one()
        self = self.with_company(self.company_id)
        company = self.company_id
        try:
            if not self.ev_dian_forma_pago:
                self._ev_dian_leer_factura()
            if self.ev_dian_forma_pago == '2' and not self.ev_dian_cuadrada:
                self._ev_dian_cuadrar()
            self._ev_dian_clasificar()
            self._ev_dian_commit()
            if company.ev_dian_activo and self.ev_dian_estado in ('pendiente', 'acuse', 'recibo'):
                if not company._ev_dian_firmante_listo():
                    raise UserError(_('Falta configurar quién recibe en %s.', company.name))
                codigos = ['030'] + (['032', '033'] if self.ev_dian_aceptar else [])
                for code in codigos:
                    if not self._has_success_event(code):
                        self._ev_dian_enviar(code)
            self.write({'ev_dian_error': False, 'ev_dian_intentos': 0, 'ev_dian_siguiente': False})
            ok = True
        except Exception as e:  # noqa: BLE001 - una factura no puede frenar a las demás
            self._ev_dian_rollback()
            _logger.warning('Eventos DIAN %s: %s', self.ref, e)
            self.write({
                'ev_dian_error': str(e)[:500],
                'ev_dian_intentos': self.ev_dian_intentos + 1,
                'ev_dian_siguiente': fields.Datetime.now() + timedelta(hours=6),
            })
            ok = False
        self._ev_dian_clasificar()
        self._ev_dian_commit()
        return ok

    @api.model
    def _ev_dian_dominio(self, company):
        listos = [('ev_dian_estado', 'in', [False, 'consultar'])]
        if company.ev_dian_activo:
            listos = ['|', ('ev_dian_estado', 'in', [False, 'consultar', 'pendiente']),
                      '&', ('ev_dian_aceptar', '=', True), ('ev_dian_estado', 'in', ['acuse', 'recibo'])]
        return [
            ('company_id', '=', company.id), ('move_type', '=', 'in_invoice'), ('state', '=', 'posted'),
            ('cufe_cuds_other_system', '!=', False), ('invoice_date', '>=', company.ev_dian_desde),
            '|', ('ev_dian_siguiente', '=', False), ('ev_dian_siguiente', '<=', fields.Datetime.now()),
        ] + listos

    @api.model
    def _cron_eventos_dian(self, segundos=480):
        fin = time.monotonic() + segundos
        Cron, Doc = self.env['ir.cron'], self.env['secadora.dian.documento']
        companies = self.env['res.company'].search([('ev_dian_desde', '!=', False)])
        fallos = 0
        for company in companies:
            # Primero las notas crédito: deciden qué facturas no se deben enviar.
            for nc in Doc.search([('company_id', '=', company.id), ('tipo', '=', 'nc'),
                                  ('ref_consultada', '=', False)]):
                if time.monotonic() > fin:
                    break
                try:
                    nc._consultar_referencia()
                    self._ev_dian_commit()
                except Exception as e:  # noqa: BLE001
                    self._ev_dian_rollback()
                    _logger.warning('Nota crédito %s: %s', nc.numero, e)
                    fallos += 1
                    if fallos >= 5:
                        return
            sin_ref = Doc.search_count([('company_id', '=', company.id), ('tipo', '=', 'nc'),
                                        ('ref_consultada', '=', False)])
            if sin_ref:
                _logger.warning('Eventos DIAN: %s notas crédito sin consultar en %s; no se envía.',
                                sin_ref, company.name)
                continue
            dominio = self._ev_dian_dominio(company)
            for move in self.search(dominio, order='invoice_date, id'):
                if time.monotonic() > fin:
                    break
                fallos = 0 if move._ev_dian_procesar() else fallos + 1
                if fallos >= 5:
                    _logger.warning('Eventos DIAN: 5 fallos seguidos, se detiene hasta la próxima corrida.')
                    return
        pendientes = sum(self.search_count(self._ev_dian_dominio(c)) for c in companies)
        if pendientes and self.env.context.get('cron_id'):
            Cron.browse(self.env.context['cron_id'])._trigger()

    # ---------------------------------------------------------------- botones
    def _ev_dian_encolar(self):
        self.env.ref('secadora_eventos_dian.cron_eventos_dian').sudo()._trigger()
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success', 'title': _('Eventos DIAN'),
                       'message': _('%s facturas en cola. Se procesan en unos minutos.', len(self)),
                       'next': {'type': 'ir.actions.act_window_close'}},
        }

    def action_ev_dian_aceptar(self):
        malas = self.filtered(lambda m: m.ev_dian_estado not in ('pendiente', 'acuse', 'recibo'))
        if malas:
            raise UserError(_('Estas facturas no se pueden aceptar por su estado: %s',
                              ', '.join(malas[:15].mapped(lambda m: m.ref or m.name))))
        apagadas = self.company_id.filtered(lambda c: not c.ev_dian_activo)
        if apagadas:
            raise UserError(_('El envío está apagado en: %s', ', '.join(apagadas.mapped('name'))))
        self.write({'ev_dian_aceptar': True})
        return self._ev_dian_encolar()

    def action_ev_dian_reintentar(self):
        self.write({'ev_dian_intentos': 0, 'ev_dian_siguiente': False, 'ev_dian_cuadrada': False})
        self._ev_dian_clasificar()
        return self._ev_dian_encolar()

    def action_ev_dian_excluir(self):
        self.write({'ev_dian_excluir': True, 'ev_dian_aceptar': False})
        self._ev_dian_clasificar()

    def action_ev_dian_incluir(self):
        self.write({'ev_dian_excluir': False})
        self._ev_dian_clasificar()
