# -*- coding: utf-8 -*-
from unittest.mock import patch

from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

NIT = '900123456'


def factura(forma='2', nit=NIT, tipo='01'):
    return etree.fromstring(f'''<Invoice><ID>FE1</ID><InvoiceTypeCode>{tipo}</InvoiceTypeCode>
      <AccountingSupplierParty><Party><PartyTaxScheme><RegistrationName>PROV &amp; CIA</RegistrationName>
        <CompanyID schemeID="3">800111222</CompanyID></PartyTaxScheme></Party></AccountingSupplierParty>
      <AccountingCustomerParty><Party><PartyTaxScheme><CompanyID>{nit}</CompanyID></PartyTaxScheme></Party></AccountingCustomerParty>
      <PaymentMeans><ID>{forma}</ID></PaymentMeans></Invoice>''')


def estado(*eventos):
    import base64
    if not eventos:
        return etree.fromstring('<r><StatusCode>67</StatusCode></r>')
    docs = ''.join(f'''<DocumentResponse><Response><ResponseCode>{c}</ResponseCode></Response>
      <DocumentReference><ID>{n}</ID><UUID>cude{n}</UUID></DocumentReference></DocumentResponse>''' for c, n in eventos)
    b = base64.b64encode(f'<AR>{docs}</AR>'.encode()).decode()
    return etree.fromstring(f'<r><StatusCode>00</StatusCode><XmlBase64Bytes>{b}</XmlBase64Bytes></r>')


@tagged('post_install', '-at_install', 'eventos_dian')
class TestEventosDian(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.partner_id.vat_co = NIT
        firmante = cls.env['res.partner'].create({'name': 'Firmante'})
        firmante.vat_co = '74750290'
        cls.company.write({
            'ev_dian_desde': '2026-01-01', 'ev_dian_activo': True, 'ev_dian_firmante_id': firmante.id,
            'ev_dian_nombres': 'JOSE', 'ev_dian_apellidos': 'V', 'ev_dian_cargo': 'Propietario'})
        cls.partner = cls.env['res.partner'].create({'name': 'Proveedor'})
        cls.enviados = []

    def setUp(self):
        super().setUp()
        self.enviados.clear()
        self.rechazar = False
        test = self

        def enviar(ev):
            if test.rechazar:
                ev.response_message_dian = '<p>Regla: LGC01, Rechazo</p>'
                return
            test.enviados.append(ev.response_code)
            ev.write({'status': 'exitoso', 'state_dian_document': 'exitoso'})
        self.startPatcher(patch.object(self.env.registry['dian.application.response'], 'action_send_dian', enviar))
        self.xml, self.eventos = factura(), estado()
        reg = self.env.registry['account.move']
        self.startPatcher(patch.object(reg, '_ev_dian_xml', lambda s, c, co: test.xml))
        self.startPatcher(patch.object(reg, '_ev_dian_soap', lambda s, *a: test.eventos))

    def _factura(self, cufe='a' * 96):
        m = self.env['account.move'].create({
            'move_type': 'in_invoice', 'partner_id': self.partner.id, 'ref': 'MAL ESCRITA',
            'invoice_date': '2026-12-01', 'cufe_cuds_other_system': cufe})
        self.env.cr.execute("UPDATE account_move SET state='posted' WHERE id=%s", [m.id])
        m.invalidate_recordset()
        return m

    def test_acuse_y_no_acepta_solo(self):
        m = self._factura()
        self.assertTrue(m._ev_dian_procesar(), m.ev_dian_error)
        self.assertEqual((self.enviados, m.ev_dian_estado), (['030'], 'acuse'))
        self.assertEqual(m.event_ids.document_referenced, 'FE1')
        self.assertEqual(m.event_ids.doc_adq, '800111222')
        m._ev_dian_procesar()
        self.assertEqual(self.enviados, ['030'])

    def test_aceptar_en_orden(self):
        m = self._factura()
        m._ev_dian_procesar()
        m.action_ev_dian_aceptar()
        self.assertTrue(m._ev_dian_procesar(), m.ev_dian_error)
        self.assertEqual((self.enviados, m.ev_dian_estado), (['030', '032', '033'], 'aceptada'))

    def test_contado_y_soporte_no_se_envian(self):
        self.xml = factura('1')
        m = self._factura()
        m._ev_dian_procesar()
        self.xml = factura('2', nit='1', tipo='05')
        s = self._factura('b' * 96)
        s._ev_dian_procesar()
        self.assertEqual((self.enviados, m.ev_dian_estado, s.ev_dian_estado), ([], 'no_aplica', 'no_aplica'))
        with self.assertRaises(UserError):
            m.action_ev_dian_aceptar()

    def test_nota_credito_no_se_envia(self):
        m = self._factura()
        self.env['secadora.dian.documento'].create({
            'company_id': self.company.id, 'tipo': 'nc', 'cufe': 'n1', 'ref_consultada': True, 'ref_cufe': 'a' * 96})
        m._ev_dian_procesar()
        self.assertEqual((self.enviados, m.ev_dian_estado), ([], 'nota_credito'))

    def test_recupera_lo_que_ya_tiene_la_dian(self):
        self.eventos = estado(('030', 'ACR9'))
        m = self._factura()
        self.assertTrue(m._ev_dian_procesar(), m.ev_dian_error)
        self.assertEqual((self.enviados, m.ev_dian_estado), ([], 'acuse'))
        self.assertEqual((m.event_ids.name, m.event_ids.cude, m.event_ids.was_recovered), ('ACR9', 'cudeACR9', True))

    def test_envio_apagado_solo_consulta(self):
        self.company.ev_dian_activo = False
        m = self._factura()
        m._ev_dian_procesar()
        self.assertEqual((self.enviados, m.ev_dian_estado), ([], 'pendiente'))

    def test_otra_empresa_y_rechazo(self):
        self.xml = factura(nit='1')
        m = self._factura()
        self.assertFalse(m._ev_dian_procesar())
        self.assertIn('NIT 1', m.ev_dian_error)
        self.xml, self.rechazar = factura(), True
        r = self._factura('c' * 96)
        for _i in range(3):
            self.assertFalse(r._ev_dian_procesar())
        self.assertIn('LGC01', r.ev_dian_error)
        self.assertEqual((self.enviados, r.ev_dian_estado, r.ev_dian_cuadrada), ([], 'error', False))
