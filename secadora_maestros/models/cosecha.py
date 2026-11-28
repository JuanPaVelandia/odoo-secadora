# -*- coding: utf-8 -*-

import unicodedata

from odoo import models, api


def _norm(texto):
    texto = unicodedata.normalize('NFKD', texto or '')
    texto = texto.encode('ascii', 'ignore').decode().upper()
    return ' '.join(texto.split())


class AccountAnalyticAccount(models.Model):
    """La Cosecha es una cuenta analítica del plan "Cosecha" (2026 secano,
    2026 riego, 2027 secano...): una por ciclo, compartida entre empresas y la
    misma que llevan las facturas. Aquí está lo que todos los módulos
    necesitan saber de ella."""
    _inherit = 'account.analytic.account'

    @api.model
    def _secadora_plan_cosecha(self):
        # El plan lo crea paramo_agro_costing, que no es dependencia: si no
        # está, se busca por nombre.
        plan = self.env.ref('paramo_agro_costing.plan_cosecha', raise_if_not_found=False)
        if not plan:
            plan = self.env['account.analytic.plan'].sudo().search(
                [('name', '=ilike', 'cosecha')], limit=1)
        return plan

    @api.model
    def _secadora_dominio_cosecha(self):
        plan = self._secadora_plan_cosecha()
        return [('plan_id', '=', plan.id)] if plan else [('id', '=', 0)]

    @api.model
    def _secadora_cosechas_por_nombre(self):
        """{nombre normalizado: cuenta}. Los nombres buenos están en español;
        la traducción en_US de la base guarda nombres viejos."""
        activos = dict(self.env['res.lang'].sudo().get_installed())
        lang = 'es_CO' if 'es_CO' in activos else self.env.lang
        cuentas = self.sudo().with_context(lang=lang).search(
            self._secadora_dominio_cosecha(), order='id')
        por_nombre = {}
        # Primero las compartidas (sin empresa): son las que deben quedar.
        for cuenta in cuentas.sorted(lambda c: bool(c.company_id)):
            por_nombre.setdefault(_norm(cuenta.name), cuenta.with_env(self.env))
        return por_nombre

    @api.model
    def _secadora_nombre_cosecha(self, fecha):
        """Cosecha en la que cae lo que se recoge en una fecha: de julio a
        diciembre sale el secano de ese año; de enero a junio, el riego
        sembrado el año anterior."""
        if not fecha:
            return False
        return ('%d SECANO' % fecha.year if fecha.month >= 7
                else '%d RIEGO' % (fecha.year - 1))

    @api.model
    def _secadora_cosecha_por_fecha(self, fecha, por_nombre=None):
        """Cuenta de la cosecha de esa fecha, o vacío si aún no se ha creado.
        `por_nombre` evita repetir la búsqueda al calcular muchos registros."""
        nombre = self._secadora_nombre_cosecha(fecha)
        if not nombre:
            return self.browse()
        if por_nombre is None:
            por_nombre = self._secadora_cosechas_por_nombre()
        return por_nombre.get(nombre, self.browse())

    @api.model
    def _secadora_action_cosechas(self):
        plan = self._secadora_plan_cosecha()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cosechas',
            'res_model': 'account.analytic.account',
            'view_mode': 'list,form',
            'domain': self._secadora_dominio_cosecha(),
            'context': {'default_plan_id': plan.id, 'default_company_id': False},
        }
