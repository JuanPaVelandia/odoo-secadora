from odoo import api, fields, models, _


class MaintenanceTaskPlanLine(models.Model):
    _name = 'maintenance.task.plan.line'
    _description = 'Línea de seguimiento del plan'
    _order = 'state desc, remaining'
    _rec_name = 'display_name'

    plan_id = fields.Many2one(
        'maintenance.task.plan',
        string='Plan de tareas',
        required=True,
        ondelete='cascade',
    )
    equipment_id = fields.Many2one(
        'maintenance.equipment',
        string='Equipo',
        required=True,
    )
    counter_type_id = fields.Many2one(
        related='plan_id.counter_type_id',
        store=True,
        string='Tipo de contador',
    )
    counter_unit = fields.Char(
        related='plan_id.counter_type_id.unit',
        string='Unidad',
    )
    interval = fields.Float(
        related='plan_id.interval',
        string='Intervalo',
    )
    last_counter_reading = fields.Float(
        string='Última lectura',
    )
    next_counter_reading = fields.Float(
        string='Próxima lectura',
        compute='_compute_next_counter_reading',
        store=True,
    )
    current_counter_reading = fields.Float(
        string='Lectura actual',
    )
    remaining = fields.Float(
        string='Restante',
        compute='_compute_remaining',
        store=True,
    )
    progress_percentage = fields.Float(
        string='Progreso (%)',
        compute='_compute_remaining',
        store=True,
    )
    state = fields.Selection(
        selection=[
            ('ok', 'Al día'),
            ('warning', 'Próximo'),
            ('overdue', 'Vencido'),
        ],
        string='Estado',
        compute='_compute_remaining',
        store=True,
    )
    last_request_id = fields.Many2one(
        'maintenance.request',
        string='Última OT',
    )
    request_count = fields.Integer(
        string='Cantidad de OTs',
        compute='_compute_request_count',
    )
    company_id = fields.Many2one(
        related='plan_id.company_id',
        store=True,
    )

    @api.depends('display_name')
    def _compute_display_name(self):
        for line in self:
            line.display_name = f"{line.plan_id.name} - {line.equipment_id.name}"

    @api.depends('last_counter_reading', 'plan_id.interval')
    def _compute_next_counter_reading(self):
        for line in self:
            line.next_counter_reading = line.last_counter_reading + line.plan_id.interval

    @api.depends('next_counter_reading', 'current_counter_reading', 'plan_id.interval',
                 'plan_id.anticipacion')
    def _compute_remaining(self):
        for line in self:
            interval = line.plan_id.interval or 1.0
            line.remaining = line.next_counter_reading - line.current_counter_reading
            elapsed = line.current_counter_reading - line.last_counter_reading
            line.progress_percentage = min((elapsed / interval) * 100.0, 100.0) if interval else 0.0

            if line.remaining <= 0:
                line.state = 'overdue'
            elif line.remaining <= max(interval * 0.10, line.plan_id.anticipacion):
                line.state = 'warning'
            else:
                line.state = 'ok'

    def _compute_request_count(self):
        Request = self.env['maintenance.request']
        for line in self:
            line.request_count = Request.search_count([
                ('task_plan_line_id', '=', line.id),
            ])

    def action_view_requests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Órdenes de trabajo'),
            'res_model': 'maintenance.request',
            'view_mode': 'list,form',
            'domain': [('task_plan_line_id', '=', self.id)],
        }

    def _generate_requests(self):
        """Generar OTs para líneas que alcanzaron el umbral."""
        Request = self.env['maintenance.request']
        created = self.env['maintenance.request']

        for line in self:
            # Con anticipación, la OT nace antes de cumplirse el intervalo
            # (servicios que hay que agendar en el taller).
            umbral = line.next_counter_reading - (line.plan_id.anticipacion or 0.0)
            if line.current_counter_reading < umbral:
                continue

            # Verificar si ya existe una OT abierta para esta línea
            open_request = Request.search([
                ('task_plan_line_id', '=', line.id),
                ('stage_id.done', '=', False),
            ], limit=1)
            if open_request:
                continue

            unit = line.counter_unit or ''
            estimated = line.next_counter_reading
            faltan = line.next_counter_reading - line.current_counter_reading
            aviso = (f"Faltan {faltan:,.0f} {unit} para cumplir el intervalo: "
                     f"agendar el servicio.\n" if faltan > 0 else "")
            note = (
                f"{aviso}"
                f"Estimado del cambio: {estimated:,.0f} {unit}\n"
                f"Última lectura: {line.last_counter_reading:,.0f} {unit} + "
                f"Intervalo: {line.interval:,.0f} {unit}"
            )
            description = line.plan_id.description or ''
            if description:
                description = f"{description}\n\n{note}"
            else:
                description = note

            # La OT nace en la compañía del EQUIPO, no en la del plan: un
            # mismo plan cubre maquinaria de varios dueños (FT, JPV, JV) y
            # Odoo rechaza el cruce entre compañías.
            company = line.equipment_id.company_id or line.plan_id.company_id
            vals = {
                'name': line.plan_id.name,
                'equipment_id': line.equipment_id.id,
                'task_plan_id': line.plan_id.id,
                'task_plan_line_id': line.id,
                'user_id': line.plan_id.responsible_user_id.id or False,
                'category_id': line.plan_id.category_id.id or False,
                'description': description,
                'company_id': company.id,
            }
            # El equipo de mantenimiento es obligatorio en la OT. Si la
            # compañía no tiene uno propio se usa cualquiera: los equipos
            # pueden no tener compañía asignada, y quedarse sin OT por eso
            # seria peor que asignarle un equipo que luego se corrige.
            equipo_mant = self.env['maintenance.team'].sudo().search(
                [('company_id', '=', company.id)], limit=1)
            if not equipo_mant:
                equipo_mant = self.env['maintenance.team'].sudo().search([], limit=1)
            if equipo_mant:
                vals['maintenance_team_id'] = equipo_mant.id
            request = Request.with_company(company).create(vals)
            line.last_request_id = request.id
            created |= request

        return created

    @api.model
    def _cron_generate_task_plan_requests(self):
        """Cron: generar OTs para todas las líneas vencidas."""
        lines = self.search([
            ('state', 'in', ('overdue', 'warning')),
            ('plan_id.active', '=', True),
        ])
        lines._generate_requests()
