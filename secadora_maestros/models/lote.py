# -*- coding: utf-8 -*-

from odoo import models, fields, api


class SecadoraLote(models.Model):
    """Lote de finca: la identidad que no cambia de un año a otro.

    "El lote de las 55" es el mismo todos los años aunque unos se siembren 50
    hectáreas y otros 40. Lo que sí cambia por cosecha (el área sembrada, la
    variedad) vive en secadora.lote.siembra. Pesajes y labores apuntan al
    lote; el área de una cosecha se pide con _hectareas_en().
    """
    _name = 'secadora.lote'
    _description = 'Lote padre'
    _order = 'finca_id, name'

    _name_finca_unique = models.Constraint(
        'UNIQUE(name, finca_id)',
        'Ya existe un lote con ese nombre en esta finca.',
    )

    name = fields.Char(
        string='Lote padre',
        required=True,
        index=True,
        help='Nombre con el que siempre se conoce el lote en la finca (Ej: 55, '
             '180, El Bajo). No cambia de un año a otro, aunque cambie lo que '
             'se siembra.',
    )
    finca_id = fields.Many2one(
        'secadora.lugar',
        string='Finca',
        required=True,
        index=True,
        ondelete='restrict',
        domain=[('tipo', '=', 'finca')],
    )
    hectareas = fields.Float(
        string='Hectáreas normales del lote',
        digits=(10, 2),
        help='Lo que mide el lote normalmente. Se usa en las cosechas donde '
             'no se haya anotado otra cosa en "Hectáreas sembradas en cada '
             'cosecha".',
    )
    siembra_ids = fields.One2many(
        'secadora.lote.siembra',
        'lote_id',
        string='Hectáreas sembradas en cada cosecha',
    )
    active = fields.Boolean(
        string='Activo',
        default=True,
    )
    notes = fields.Text(string='Notas')

    @api.depends('name', 'finca_id.name')
    @api.depends_context('lote_con_finca')
    def _compute_display_name(self):
        # Dentro de un pesaje o una labor la finca ya está fija y basta el
        # nombre; al escoger entre todas las fincas hay tres lotes "55".
        con_finca = self.env.context.get('lote_con_finca')
        for rec in self:
            if con_finca and rec.finca_id:
                rec.display_name = '%s · %s' % (rec.finca_id.name, rec.name or '')
            else:
                rec.display_name = rec.name or ''

    @api.onchange('name')
    def _onchange_name_hectareas(self):
        """Convención de la secadora: el nombre del lote suele ser su número
        de hectáreas (Ej: lote "180" = 180 ha). Auto-llenar si está vacío."""
        if self.name and not self.hectareas:
            self.hectareas = self._hectareas_del_nombre()

    def _hectareas_del_nombre(self):
        try:
            return float((self.name or '').strip().replace(',', '.'))
        except ValueError:
            return 0.0

    def _hectareas_referencia(self):
        """Área del catálogo o, si está vacía, la que dice el nombre."""
        self.ensure_one()
        return self.hectareas or self._hectareas_del_nombre()

    def _hectareas_en(self, cosecha=None):
        """Hectáreas del lote en una cosecha: la siembra registrada si la hay
        (aunque sea cero: el lote no se sembró) y, si no, el área de
        referencia. Es la única regla; el reporte de producción la repite en
        SQL (secadora_calidad/models/produccion_lote_report.py)."""
        self.ensure_one()
        if cosecha:
            # sudo: el área no es reservada y quien consulta rendimientos no
            # siempre tiene permiso sobre el catálogo.
            siembra = self.env['secadora.lote.siembra'].sudo().search([
                ('lote_id', '=', self.id),
                ('cosecha_id', '=', cosecha.id),
            ], limit=1)
            if siembra:
                return siembra.hectareas
        return self._hectareas_referencia()
