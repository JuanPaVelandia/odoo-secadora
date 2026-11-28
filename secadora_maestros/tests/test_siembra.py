# -*- coding: utf-8 -*-

from datetime import date

from psycopg2 import IntegrityError

from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestSiembra(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Cuenta = cls.env['account.analytic.account']
        cls.plan = Cuenta._secadora_plan_cosecha() or cls.env['account.analytic.plan'].create(
            {'name': 'Cosecha'})
        # Años lejanos para no chocar con las cosechas reales de la base.
        cls.secano = Cuenta.create({'name': '2098 secano', 'plan_id': cls.plan.id})
        cls.riego = Cuenta.create({'name': '2098 riego', 'plan_id': cls.plan.id})
        cls.finca = cls.env['secadora.lugar'].create({'name': 'Finca de prueba', 'tipo': 'finca'})
        cls.lote = cls.env['secadora.lote'].create(
            {'name': 'Las 55', 'finca_id': cls.finca.id, 'hectareas': 55})

    def test_hectareas_por_cosecha(self):
        self.env['secadora.lote.siembra'].create(
            {'lote_id': self.lote.id, 'cosecha_id': self.secano.id, 'hectareas': 50})
        self.assertEqual(self.lote._hectareas_en(self.secano), 50)
        # Sin siembra en esa cosecha, o sin cosecha: el área de referencia.
        self.assertEqual(self.lote._hectareas_en(self.riego), 55)
        self.assertEqual(self.lote._hectareas_en(), 55)

    def test_siembra_en_cero_es_no_sembrado(self):
        self.env['secadora.lote.siembra'].create(
            {'lote_id': self.lote.id, 'cosecha_id': self.secano.id, 'hectareas': 0})
        self.assertEqual(self.lote._hectareas_en(self.secano), 0)

    def test_area_del_nombre(self):
        lote = self.env['secadora.lote'].create({'name': '180', 'finca_id': self.finca.id})
        self.assertEqual(lote._hectareas_en(self.secano), 180)
        self.assertEqual(self.lote.copy({'name': 'El Bajo', 'hectareas': 0})._hectareas_en(), 0)

    def test_siembra_toma_area_de_referencia(self):
        siembra = self.env['secadora.lote.siembra'].create(
            {'lote_id': self.lote.id, 'cosecha_id': self.secano.id})
        self.assertEqual(siembra.hectareas, 55)
        self.assertEqual(siembra.finca_id, self.finca)

    @mute_logger('odoo.sql_db')
    def test_una_siembra_por_lote_y_cosecha(self):
        vals = {'lote_id': self.lote.id, 'cosecha_id': self.secano.id, 'hectareas': 50}
        self.env['secadora.lote.siembra'].create(vals)
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env['secadora.lote.siembra'].create(vals)

    def test_cosecha_por_fecha(self):
        Cuenta = self.env['account.analytic.account']
        self.assertEqual(Cuenta._secadora_nombre_cosecha(date(2098, 7, 1)), '2098 SECANO')
        self.assertEqual(Cuenta._secadora_nombre_cosecha(date(2098, 12, 31)), '2098 SECANO')
        self.assertEqual(Cuenta._secadora_nombre_cosecha(date(2099, 1, 1)), '2098 RIEGO')
        self.assertEqual(Cuenta._secadora_nombre_cosecha(date(2099, 6, 30)), '2098 RIEGO')
        self.assertEqual(Cuenta._secadora_cosecha_por_fecha(date(2098, 9, 15)), self.secano)
        self.assertEqual(Cuenta._secadora_cosecha_por_fecha(date(2099, 3, 15)), self.riego)
        self.assertFalse(Cuenta._secadora_cosecha_por_fecha(date(2090, 3, 15)))

    def test_preparar_cosecha(self):
        Siembra = self.env['secadora.lote.siembra']
        Siembra.create({'lote_id': self.lote.id, 'cosecha_id': self.secano.id, 'hectareas': 40})
        otro = self.env['secadora.lote'].create(
            {'name': 'El Bajo', 'finca_id': self.finca.id, 'hectareas': 12})
        asistente = self.env['secadora.preparar.cosecha'].create({
            'cosecha_id': self.riego.id,
            'cosecha_origen_id': self.secano.id,
            'finca_ids': [(6, 0, self.finca.ids)],
        })
        asistente.action_preparar()
        nuevas = Siembra.search([('cosecha_id', '=', self.riego.id)])
        # Solo se copia lo que se sembró en la cosecha de origen.
        self.assertEqual(nuevas.lote_id, self.lote)
        self.assertEqual(nuevas.hectareas, 40)
        # Repetir no duplica; sin origen entran todos los lotes de la finca.
        asistente.cosecha_origen_id = False
        asistente.action_preparar()
        nuevas = Siembra.search([('cosecha_id', '=', self.riego.id)])
        self.assertEqual(nuevas.lote_id, self.lote | otro)
        self.assertEqual(nuevas.filtered(lambda s: s.lote_id == otro).hectareas, 12)

    def test_dueno_y_sociedad(self):
        Partner = self.env['res.partner']
        dueno = Partner.create({'name': 'Dueño de prueba'})
        self.assertFalse(dueno.es_dueno_finca)
        self.finca.dueno_id = dueno
        dueno.invalidate_recordset(['es_dueno_finca'])
        self.assertTrue(dueno.es_dueno_finca)
        self.assertIn(dueno, Partner.search([('es_dueno_finca', '=', True)]))
