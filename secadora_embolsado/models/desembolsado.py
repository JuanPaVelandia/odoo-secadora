# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError, ValidationError

# Diferencia (kg) que se tolera entre los kilos indicados por origen y el neto
# de la báscula antes de pedir que se corrija el reparto.
TOLERANCIA_REPARTO_KG = 1.0


class PesajeOrigenArroz(models.Model):
    """De dónde salió el arroz que se lleva un pesaje de salida.

    Es el registro del DESEMBOLSADO: cada línea dice que una parte del neto del
    camión salió de una silobolsa o de un contenedor del tablero (un silo
    metálico, por ejemplo). Un mismo camión puede cargar de varios orígenes.

    Lo desembolsado de una silobolsa NO se limita a lo que se embolsó: entre un
    pesaje y otro el arroz cambia (humedad, merma, básculas distintas), así que
    la silobolsa lleva las dos cifras por separado y la diferencia queda a la
    vista cuando se marca vacía.
    """
    _name = 'secadora.pesaje.origen.arroz'
    _description = 'Origen del Arroz de un Pesaje de Salida'
    _order = 'pesaje_id desc, sequence, id'
    _kg_indicados_no_negativo = models.Constraint(
        'CHECK(kg_indicados >= 0)',
        'Los kilos indicados no pueden ser negativos.',
    )

    pesaje_id = fields.Many2one(
        'secadora.pesaje',
        string='Pesaje',
        required=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        related='pesaje_id.company_id',
        store=True,
        index=True,
    )
    sequence = fields.Integer(default=10)
    tipo_origen = fields.Selection([
        ('silobolsa', 'Silobolsa'),
        ('contenedor', 'Silo / Contenedor'),
    ], string='Sale de', required=True, default='silobolsa')
    silobolsa_id = fields.Many2one(
        'secadora.silobolsa',
        string='Silobolsa',
        ondelete='restrict',
        index=True,
        domain=[('state', '!=', 'vaciado')],
    )
    sitio_id = fields.Many2one(
        'secadora.sitio.muestra',
        string='Silo / Contenedor',
        ondelete='restrict',
        index=True,
        domain=[('es_contenedor', '=', True)],
    )
    origen_nombre = fields.Char(
        string='Origen',
        compute='_compute_origen_nombre',
    )
    kg_indicados = fields.Float(
        string='Kg Indicados',
        digits=(12, 2),
        help='Kilos que salieron de este origen. Déjelo en cero en UNA línea '
             'para que tome lo que falte del neto de la báscula (si el camión '
             'cargó de un solo origen, no hay que escribir nada).',
    )
    peso_kg = fields.Float(
        string='Peso (Kg)',
        digits=(12, 2),
        compute='_compute_peso_kg',
        store=True,
        help='Kilos del neto del pesaje que corresponden a este origen.',
    )
    queda_vacia = fields.Boolean(
        string='Queda Vacía',
        help='Marque si con este camión se terminó la silobolsa. Al completar '
             'el pesaje la silobolsa pasa a "Vacía" y su saldo queda en cero; '
             'lo que falte o sobre frente a lo embolsado queda como diferencia.',
    )
    pesaje_state = fields.Selection(
        related='pesaje_id.state',
        store=True,
        string='Estado del Pesaje',
    )
    fecha = fields.Datetime(
        string='Fecha de Salida',
        related='pesaje_id.hora_salida',
        store=True,
        index=True,
    )
    placa_texto = fields.Char(related='pesaje_id.placa_texto', string='Placa')
    tercero_id = fields.Many2one(related='pesaje_id.tercero_id', string='Tercero')
    silobolsa_embolsado_kg = fields.Float(
        related='silobolsa_id.peso_total_kg',
        string='Embolsado (Kg)',
    )
    silobolsa_saldo_kg = fields.Float(
        related='silobolsa_id.saldo_kg',
        string='Saldo Silobolsa (Kg)',
    )

    # --- Descuento en el tablero (solo origen contenedor) ---
    movimiento_ids = fields.One2many(
        'secadora.movimiento.arroz',
        'pesaje_origen_id',
        string='Movimientos de Arroz',
    )
    objetivo_aplicado_kg = fields.Float(
        string='Kg Pedidos al Tablero',
        digits=(12, 2),
        readonly=True,
        copy=False,
        help='Kilos de esta línea con los que se hizo el último descuento.',
    )
    descontado_kg = fields.Float(
        string='Descontado del Tablero (Kg)',
        digits=(12, 2),
        readonly=True,
        copy=False,
    )
    sin_descontar_kg = fields.Float(
        string='Sin Descontar (Kg)',
        digits=(12, 2),
        compute='_compute_sin_descontar',
        help='Kilos que salieron por báscula pero que el tablero no tenía en '
             'ese contenedor. No bloquea el pesaje: queda para revisar.',
    )

    # ------------------------------------------------------------------
    # Cálculos
    # ------------------------------------------------------------------

    @api.depends('tipo_origen', 'silobolsa_id', 'sitio_id')
    def _compute_origen_nombre(self):
        for rec in self:
            if rec.tipo_origen == 'silobolsa':
                rec.origen_nombre = rec.silobolsa_id.name or ''
            else:
                rec.origen_nombre = rec.sitio_id.name or ''

    @api.depends('kg_indicados', 'pesaje_id.peso_neto',
                 'pesaje_id.origen_arroz_ids.kg_indicados')
    def _compute_peso_kg(self):
        """Reparte el neto del pesaje entre sus orígenes.

        Las líneas con kilos indicados valen eso. Las que no los traen se
        reparten lo que falta del neto (lo normal es que sea una sola: "el
        resto salió de aquí"). Mientras el camión no tenga neto, las líneas sin
        kilos valen cero.
        """
        for rec in self:
            if rec.kg_indicados:
                rec.peso_kg = rec.kg_indicados
                continue
            lineas = rec.pesaje_id.origen_arroz_ids
            sin_kilos = lineas.filtered(lambda l: not l.kg_indicados)
            resto = rec.pesaje_id.peso_neto - sum(lineas.mapped('kg_indicados'))
            rec.peso_kg = max(resto, 0.0) / (len(sin_kilos) or 1)

    @api.depends('tipo_origen', 'objetivo_aplicado_kg', 'descontado_kg')
    def _compute_sin_descontar(self):
        for rec in self:
            if rec.tipo_origen == 'contenedor':
                rec.sin_descontar_kg = max(rec.objetivo_aplicado_kg - rec.descontado_kg, 0.0)
            else:
                rec.sin_descontar_kg = 0.0

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------

    @api.onchange('tipo_origen')
    def _onchange_tipo_origen(self):
        if self.tipo_origen == 'silobolsa':
            self.sitio_id = False
        else:
            self.silobolsa_id = False
            self.queda_vacia = False

    @api.constrains('tipo_origen', 'silobolsa_id', 'sitio_id', 'pesaje_id')
    def _check_origen(self):
        for rec in self:
            if rec.pesaje_id.direccion != 'salida':
                raise ValidationError(
                    'El origen del arroz solo aplica a pesajes de salida '
                    '(%s no lo es).' % (rec.pesaje_id.name or 'este pesaje')
                )
            if rec.tipo_origen == 'silobolsa' and not rec.silobolsa_id:
                raise ValidationError('Indique de qué silobolsa salió el arroz.')
            if rec.tipo_origen == 'contenedor' and not rec.sitio_id:
                raise ValidationError('Indique de qué silo o contenedor salió el arroz.')
            repetidas = rec.pesaje_id.origen_arroz_ids.filtered(
                lambda l: l.id != rec.id
                and l.tipo_origen == rec.tipo_origen
                and l.silobolsa_id == rec.silobolsa_id
                and l.sitio_id == rec.sitio_id
            )
            if repetidas:
                raise ValidationError(
                    'El origen %s está repetido en el pesaje. Deje una sola '
                    'línea por silobolsa o contenedor.' % rec.origen_nombre
                )

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Coherencia aunque la línea venga por código: un solo origen
            if vals.get('tipo_origen', 'silobolsa') == 'silobolsa':
                vals['sitio_id'] = False
            else:
                vals['silobolsa_id'] = False
                vals['queda_vacia'] = False
        return super().create(vals_list)

    def write(self, vals):
        # Cambiar el contenedor de una línea ya descontada: primero se devuelve
        # el arroz al contenedor anterior; el pesaje vuelve a descontar del
        # nuevo al terminar de guardar.
        if {'tipo_origen', 'sitio_id'} & set(vals):
            self._revertir_descuento_contenedor()
        return super().write(vals)

    def unlink(self):
        self._revertir_descuento_contenedor()
        return super().unlink()

    # ------------------------------------------------------------------
    # Descuento del tablero (origen contenedor)
    # ------------------------------------------------------------------

    def _ajustar_descuento_contenedor(self, objetivo):
        """Deja descontados `objetivo` kilos del contenedor. Idempotente.

        Se llama cada vez que cambia algo del pesaje (estado, pesos, líneas):
        si lo descontado ya corresponde al objetivo no hace nada; si no,
        devuelve lo anterior y descuenta de nuevo.
        """
        self.ensure_one()
        if self.tipo_origen != 'contenedor':
            objetivo = 0.0
        if abs(objetivo - self.objetivo_aplicado_kg) <= 0.01:
            return
        self._revertir_descuento_contenedor()
        if objetivo > 0.01:
            self._aplicar_descuento_contenedor(objetivo)

    def _aplicar_descuento_contenedor(self, objetivo):
        """Descuenta `objetivo` kilos del contenedor, de la tarjeta más vieja a
        la más nueva (FIFO), igual que un viaje de embolsado.

        Si el tablero tiene menos arroz del que pesó la báscula NO se bloquea
        el pesaje (el camión ya está cargado): se descuenta lo que haya y el
        faltante queda en `sin_descontar_kg` y en el historial del pesaje.
        """
        self.ensure_one()
        # sudo: el descuento es consecuencia del pesaje; el basculero no tiene
        # permiso de escritura sobre las tarjetas del tablero.
        linea = self.sudo()
        pesaje = linea.pesaje_id
        sitio = linea.sitio_id
        Posicion = self.env['secadora.posicion.arroz'].sudo()
        Movimiento = self.env['secadora.movimiento.arroz'].sudo()

        posiciones = Posicion.search([
            ('sitio_id', '=', sitio.id),
            ('state', '=', 'activo'),
            ('es_preasignado', '=', False),
            ('company_id', 'in', [pesaje.company_id.id, False]),
        ], order='fecha_ingreso asc, id asc')
        if posiciones:
            self.env.cr.execute(
                'SELECT id FROM secadora_posicion_arroz WHERE id IN %s FOR UPDATE NOWAIT',
                [tuple(posiciones.ids)]
            )
            posiciones.invalidate_recordset(['peso_kg', 'state'])
            posiciones = posiciones.filtered(lambda p: p.state == 'activo')

        # En contenedores de arroz seco el camión pesa kilos SECOS: se descuenta
        # sobre el seco estimado de cada tarjeta, convertido a su equivalente
        # verde (la tarjeta contabiliza en verde de báscula).
        en_seco = sitio.mostrar_estimacion_seco
        restante = objetivo
        for pos in posiciones:
            if restante <= 0.01:
                break
            factor = pos._factor_seco() if en_seco else 1.0
            disponible = pos.peso_kg * factor
            descuento = min(disponible, restante)
            if descuento <= 0:
                continue
            if disponible - descuento <= 0.01:
                descuento_verde = pos.peso_kg
                pos.write({'peso_kg': 0, 'state': 'despachado'})
            else:
                descuento_verde = descuento / factor if factor else descuento
                pos.write({'peso_kg': pos.peso_kg - descuento_verde})
            if en_seco:
                detalle = 'Salida: %.2f kg secos (%.2f kg verdes) desde %s (pesaje %s)' % (
                    descuento, descuento_verde, sitio.name, pesaje.name)
            else:
                detalle = 'Salida: %.2f kg desde %s (pesaje %s)' % (
                    descuento, sitio.name, pesaje.name)
            Movimiento.create({
                'posicion_id': pos.id,
                'sitio_origen_id': sitio.id,
                'peso_kg': descuento_verde,
                'tipo': 'despacho',
                'pesaje_origen_id': linea.id,
                'notas': detalle,
            })
            restante -= descuento

        linea.write({
            'objetivo_aplicado_kg': objetivo,
            'descontado_kg': objetivo - max(restante, 0.0),
        })
        if restante > TOLERANCIA_REPARTO_KG:
            pesaje.message_post(body=(
                'El tablero no tenía suficiente arroz en %s: salieron %.0f kg '
                'por báscula y solo se pudieron descontar %.0f kg. Quedan '
                '%.0f kg sin descontar; revise las tarjetas de ese contenedor.'
            ) % (sitio.name, objetivo, objetivo - restante, restante))

    def _revertir_descuento_contenedor(self):
        """Devuelve a las tarjetas lo que estas líneas habían descontado."""
        Movimiento = self.env['secadora.movimiento.arroz'].sudo()
        for linea in self.sudo():
            descuentos = linea.movimiento_ids.filtered(
                lambda m: m.sitio_origen_id and not m.salida_revertida)
            if descuentos:
                posiciones = descuentos.mapped('posicion_id')
                self.env.cr.execute(
                    'SELECT id FROM secadora_posicion_arroz WHERE id IN %s FOR UPDATE NOWAIT',
                    [tuple(posiciones.ids)]
                )
                posiciones.invalidate_recordset(['peso_kg', 'state'])
            for mov in descuentos:
                pos = mov.posicion_id
                vals = {'peso_kg': pos.peso_kg + mov.peso_kg}
                if pos.state == 'despachado' and pos.peso_kg <= 0.01:
                    # La salida la había dejado en cero: vuelve al tablero
                    vals['state'] = 'activo'
                elif pos.state != 'activo':
                    raise UserError(
                        'La tarjeta %s ya no está activa (%s); no se le puede '
                        'devolver el arroz del pesaje %s. Reactívela primero.' % (
                            pos.name, pos.state, linea.pesaje_id.name)
                    )
                pos.write(vals)
                Movimiento.create({
                    'posicion_id': pos.id,
                    'sitio_destino_id': mov.sitio_origen_id.id,
                    'peso_kg': mov.peso_kg,
                    'tipo': 'despacho',
                    'pesaje_origen_id': linea.id,
                    'salida_revertida': True,
                    'notas': 'Reversa de salida: +%.2f kg devueltos (pesaje %s)' % (
                        mov.peso_kg, linea.pesaje_id.name),
                })
            descuentos.write({'salida_revertida': True})
            if linea.objetivo_aplicado_kg or linea.descontado_kg:
                linea.write({'objetivo_aplicado_kg': 0.0, 'descontado_kg': 0.0})


class SecadoraPesaje(models.Model):
    _inherit = 'secadora.pesaje'

    origen_arroz_ids = fields.One2many(
        'secadora.pesaje.origen.arroz',
        'pesaje_id',
        string='Origen del Arroz',
        copy=False,
        help='De qué silobolsas o silos salió el arroz de este pesaje de salida.',
    )
    peso_origen_arroz_kg = fields.Float(
        string='Kg Asignados a Orígenes',
        digits=(12, 2),
        compute='_compute_peso_origen_arroz',
    )
    origen_arroz_resumen = fields.Char(
        string='Sale de',
        compute='_compute_peso_origen_arroz',
    )

    @api.depends('origen_arroz_ids.peso_kg', 'origen_arroz_ids.tipo_origen',
                 'origen_arroz_ids.silobolsa_id', 'origen_arroz_ids.sitio_id')
    def _compute_peso_origen_arroz(self):
        for rec in self:
            rec.peso_origen_arroz_kg = sum(rec.origen_arroz_ids.mapped('peso_kg'))
            rec.origen_arroz_resumen = ', '.join(
                n for n in rec.origen_arroz_ids.mapped('origen_nombre') if n)

    def _validar_origen_arroz(self):
        """El reparto por orígenes debe cuadrar con el neto de la báscula."""
        self.ensure_one()
        lineas = self.origen_arroz_ids
        if not lineas:
            return
        sin_kilos = lineas.filtered(lambda l: not l.kg_indicados)
        indicados = sum(lineas.mapped('kg_indicados'))
        if len(sin_kilos) > 1:
            raise UserError(
                'El pesaje %s tiene %d orígenes de arroz sin kilos indicados. '
                'Solo uno puede quedar en cero (toma lo que falte del neto); '
                'escriba los kilos de los demás.' % (self.name, len(sin_kilos))
            )
        if indicados - self.peso_neto > TOLERANCIA_REPARTO_KG:
            raise UserError(
                'Los kilos indicados por origen (%.0f kg) superan el neto de la '
                'báscula (%.0f kg) en el pesaje %s. Corrija el reparto, o deje '
                'una línea en cero para que tome el resto.' % (
                    indicados, self.peso_neto, self.name)
            )
        if not sin_kilos and self.peso_neto - indicados > TOLERANCIA_REPARTO_KG:
            raise UserError(
                'Los kilos indicados por origen (%.0f kg) no completan el neto '
                'de la báscula (%.0f kg) en el pesaje %s. Deje una línea en '
                'cero para que tome el resto, o agregue el origen que falta.' % (
                    indicados, self.peso_neto, self.name)
            )
        if sin_kilos and self.peso_neto - indicados <= 0.01:
            raise UserError(
                'En el pesaje %s no quedan kilos para el origen %s: los demás '
                'ya suman todo el neto (%.0f kg). Quite esa línea o corrija '
                'los kilos.' % (self.name, sin_kilos.origen_nombre, self.peso_neto)
            )

    def _sincronizar_origen_arroz(self):
        """Pone al día lo que el pesaje descuenta de silos y silobolsas.

        El desembolsado de las silobolsas es calculado (suma de las líneas de
        pesajes completados), así que solo hay que mantener el descuento de los
        contenedores del tablero y marcar vacías las silobolsas que se
        terminaron. Se puede llamar las veces que sea.
        """
        for pesaje in self:
            lineas = pesaje.origen_arroz_ids
            if not lineas:
                continue
            completado = pesaje.state == 'completado'
            if completado:
                pesaje._validar_origen_arroz()
            for linea in lineas:
                linea._ajustar_descuento_contenedor(linea.peso_kg if completado else 0.0)
            if completado:
                terminadas = lineas.filtered(
                    lambda l: l.queda_vacia and l.silobolsa_id.state != 'vaciado'
                ).mapped('silobolsa_id')
                if terminadas:
                    terminadas.sudo()._marcar_vacia(
                        fecha=pesaje.hora_salida,
                        motivo='Terminada con el pesaje %s' % pesaje.name,
                    )

    def action_segunda_pesada(self):
        res = super().action_segunda_pesada()
        self._sincronizar_origen_arroz()
        return res

    def write(self, vals):
        res = super().write(vals)
        if {'state', 'peso_bruto', 'peso_tara', 'origen_arroz_ids'} & set(vals):
            self._sincronizar_origen_arroz()
        return res

    def unlink(self):
        # El cascade borra las líneas por SQL, sin pasar por su unlink:
        # devolver aquí lo descontado del tablero.
        self.mapped('origen_arroz_ids')._revertir_descuento_contenedor()
        return super().unlink()
