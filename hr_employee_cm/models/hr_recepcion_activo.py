import base64
import os

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.modules.module import get_module_path


class HrRecepcionActivo(models.Model):
    _name = 'hr.recepcion.activo'
    _description = 'Recepción de Activos'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(
        string='Secuencia',
        required=True,
        copy=False,
        readonly=True,
        default='Nuevo',
        tracking=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Borrador'),
            ('received', 'Recibido'),
        ],
        string='Estado',
        default='draft',
        required=True,
        tracking=True,
    )
    employee_id = fields.Many2one(
        comodel_name='hr.employee',
        string='Empleado',
        required=True,
        tracking=True,
    )
    received_by_id = fields.Many2one(
        comodel_name='res.users',
        string='Recibido',
        default=lambda self: self.env.user,
        readonly=True,
        required=True,
    )
    reception_date = fields.Date(
        string='Fecha de recepción',
        default=fields.Date.context_today,
        required=True,
    )
    llave_line_ids = fields.One2many(
        comodel_name='hr.recepcion.activo.llave.line',
        inverse_name='recepcion_id',
        string='LLaves',
    )
    line_ids = fields.One2many(
        comodel_name='hr.recepcion.activo.line',
        inverse_name='recepcion_id',
        string='Activos Asignados',
    )
    observaciones = fields.Text(string='Observaciones')
    picking_id = fields.Many2one(
        comodel_name='stock.picking',
        string='Recepción de Inventario',
        readonly=True,
        copy=False,
    )
    picking_ids = fields.Many2many(
        comodel_name='stock.picking',
        string='Recepciones de Inventario',
        readonly=True,
        copy=False,
    )
    picking_count = fields.Integer(
        compute='_compute_picking_count',
        string='Cantidad de Recepciones',
    )
    entrega_ids = fields.One2many(
        comodel_name='hr.entrega.activo',
        inverse_name='reception_id',
        string='Entregas',
    )
    entrega_count = fields.Integer(
        compute='_compute_entrega_count',
        string='Cantidad de Entregas',
    )
    is_developer = fields.Boolean(
        compute='_compute_is_developer',
        string='Es modo desarrollador',
    )

    def _get_logo_cm_data_uri(self):
        self.ensure_one()
        search_roots = [
            '/home/andreanvarela/test_repository/hr_employee_cm',
        ]

        module_path = get_module_path('hr_employee_cm')
        if module_path and module_path not in search_roots:
            search_roots.append(module_path)

        current_module_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        if current_module_root not in search_roots:
            search_roots.append(current_module_root)

        direct_candidates = []
        for root in search_roots:
            direct_candidates.extend([
                os.path.join(root, 'static', 'src', 'logo_cm.png'),
                os.path.join(root, 'static', 'src', 'img', 'logo_cm.png'),
                os.path.join(root, 'static', 'img', 'logo_cm.png'),
                os.path.join(root, 'static', 'description', 'logo_cm.png'),
                os.path.join(root, 'logo_cm.png'),
            ])

        for path in direct_candidates:
            if os.path.isfile(path):
                with open(path, 'rb') as f:
                    b64 = base64.b64encode(f.read()).decode('ascii')
                return f'data:image/png;base64,{b64}'

        return False

    @api.depends('picking_ids', 'picking_id', 'name')
    def _compute_picking_count(self):
        for rec in self:
            if rec.id:
                rec.picking_count = len(rec._get_related_pickings())
            else:
                count = len(rec.picking_ids)
                if rec.picking_id and rec.picking_id not in rec.picking_ids:
                    count += 1
                rec.picking_count = count

    def _get_grouped_entregas(self):
        self.ensure_one()
        if 'hr.entrega.activo' not in self.env:
            return self.env['hr.entrega.activo']

        Entrega = self.env['hr.entrega.activo']
        entregas = self.entrega_ids

        if self.id and 'reception_id' in Entrega._fields:
            linked = Entrega.search([('reception_id', '=', self.id)], order='id desc')
            if linked:
                entregas |= linked

        if not entregas and self.employee_id:
            domain = [('employee_id', '=', self.employee_id.id)]
            if 'state' in Entrega._fields:
                domain.append(('state', '=', 'delivered'))
            if 'reception_id' in Entrega._fields:
                domain.append(('reception_id', '=', False))
            entregas = Entrega.search(domain, order='id desc')

        if entregas:
            entregas = Entrega.browse(list(dict.fromkeys(entregas.ids))).sorted(
                key=lambda e: e.id, reverse=True
            )
        return entregas

    @api.depends('entrega_ids', 'employee_id', 'state')
    def _compute_entrega_count(self):
        for rec in self:
            rec.entrega_count = len(rec._get_grouped_entregas())

    @api.depends_context('uid', 'debug')
    def _compute_is_developer(self):
        is_dev = bool(self.env.context.get('debug')) or self.env.user.has_group('base.group_no_one')
        for rec in self:
            rec.is_developer = is_dev

    # ==========================================================
    # SECCIÓN EXCLUSIVA DE LLAVES (TABLA)
    # ==========================================================
    def _get_pending_llaves_for_employee(self, employee):
        if not employee:
            return self.env['hr.llave.activo'] if 'hr.llave.activo' in self.env else []

        llaves_encontradas = self.env['hr.llave.activo']

        # 1. Buscar en el historial de llaves abiertas (sin fecha de recepción)
        if 'hr.llave.activo.history' in self.env:
            History = self.env['hr.llave.activo.history']
            emp_fields = [f for f in ('employee_id', 'empleado_id') if f in History._fields]
            if emp_fields:
                domain = [(emp_fields[0], '=', employee.id)]
                for date_field in ('received_date', 'return_date', 'fecha_recepcion', 'fecha_devolucion'):
                    if date_field in History._fields:
                        domain.append((date_field, '=', False))
                        break
                pendings = History.search(domain, order='id asc')
                for p in pendings:
                    if 'llave_id' in p._fields and p.llave_id and p.llave_id not in llaves_encontradas:
                        llaves_encontradas |= p.llave_id
            if llaves_encontradas:
                return llaves_encontradas

        # 2. Fallback: buscar en entregas de activos pendientes (sin recepción vinculada)
        if 'hr.entrega.activo' in self.env:
            Entrega = self.env['hr.entrega.activo']
            if 'llave_id' in Entrega._fields:
                entrega_domain = [('employee_id', '=', employee.id), ('llave_id', '!=', False)]
                if 'state' in Entrega._fields:
                    entrega_domain.append(('state', '=', 'delivered'))
                if 'reception_id' in Entrega._fields:
                    entrega_domain.append(('reception_id', '=', False))
                entregas = Entrega.search(entrega_domain, order='id asc')
                for ent in entregas:
                    llave = ent.llave_id
                    if llave and ('state' not in llave._fields or llave.state != 'available'):
                        if llave not in llaves_encontradas:
                            llaves_encontradas |= llave
                if llaves_encontradas:
                    return llaves_encontradas

        # 3. Fallback: buscar directamente en el maestro de llaves asignadas
        if 'hr.llave.activo' in self.env:
            Llave = self.env['hr.llave.activo']
            for emp_field in ('employee_id', 'assigned_employee_id', 'empleado_id'):
                if emp_field in Llave._fields:
                    domain = [(emp_field, '=', employee.id)]
                    if 'state' in Llave._fields:
                        domain.append(('state', '!=', 'available'))
                    llaves = Llave.search(domain, order='id asc')
                    if llaves:
                        return llaves

        return llaves_encontradas

    def _prepare_llave_line_vals_list(self, employee):
        if not employee:
            return []
        pending_llaves = self._get_pending_llaves_for_employee(employee)
        vals_list = []
        for llave in pending_llaves:
            vals_list.append({
                'llave_id': llave.id,
                'llave_estado': 'entregado',
            })
        return vals_list

    def _cargar_llaves_empleado(self, employee):
        self.ensure_one()
        self.llave_line_ids = [(5, 0, 0)] + [
            (0, 0, vals) for vals in self._prepare_llave_line_vals_list(employee)
        ]

    def _marcar_llave_devuelta_en_indumentaria(self, llave=None):
        self.ensure_one()
        if not self.employee_id or 'hr.employee.indumentaria.line' not in self.env:
            return

        IndumentariaLine = self.env['hr.employee.indumentaria.line']
        reception_dt = self.reception_date or fields.Date.context_today(self)
        domain = [('employee_id', '=', self.employee_id.id)]

        if 'tipo_activo' in IndumentariaLine._fields:
            domain.append(('tipo_activo', 'ilike', 'llave'))

        candidates = IndumentariaLine.search(domain, order='id desc')
        if llave and llave.name and 'product_id' in IndumentariaLine._fields:
            matched_name = candidates.filtered(
                lambda l: l.product_id and llave.name.strip().lower() in (l.product_id.display_name or '').strip().lower()
            )
            if matched_name:
                candidates = matched_name

        target = candidates.filtered(
            lambda l: getattr(l, 'state', False) not in ('available', 'disponible', 'returned')
        )[:1] or candidates[:1]

        if target:
            vals = {}
            if 'fecha_reposicion' in IndumentariaLine._fields:
                vals['fecha_reposicion'] = reception_dt
            if 'state' in IndumentariaLine._fields:
                state_field = IndumentariaLine._fields['state']
                selection_list = (
                    state_field.selection(IndumentariaLine)
                    if callable(state_field.selection)
                    else (state_field.selection or [])
                )
                valid_keys = [k for k, _lbl in selection_list]
                if 'available' in valid_keys:
                    vals['state'] = 'available'
                elif 'disponible' in valid_keys:
                    vals['state'] = 'disponible'
                else:
                    vals['state'] = 'returned'
            if vals:
                target.write(vals)

    def _procesar_recepcion_llaves(self):
        self.ensure_one()
        if not self.llave_line_ids:
            return

        reception_dt = self.reception_date or fields.Date.context_today(self)
        for line in self.llave_line_ids:
            if not line.llave_id:
                continue
            if not line.llave_estado:
                raise UserError('Debes seleccionar el Estado de la llave antes de marcar como Recibido.')

            if line.llave_estado == 'entregado':
                llave = line.llave_id
                if 'hr.llave.activo.history' in self.env and self.employee_id:
                    History = self.env['hr.llave.activo.history']
                    hist = History.search([
                        ('llave_id', '=', llave.id),
                        ('employee_id', '=', self.employee_id.id),
                        ('received_date', '=', False),
                    ], order='id asc', limit=1)
                    if hist:
                        vals = {'received_date': reception_dt}
                        if 'received_by_id' in History._fields:
                            vals['received_by_id'] = self.env.user.id
                        hist.with_context(allow_llave_reception_write=True).write(vals)

                llave_vals = {}
                if 'quantity' in llave._fields:
                    llave_vals['quantity'] = (llave.quantity or 0) + 1
                if 'state' in llave._fields:
                    still_assigned = 0
                    if 'hr.llave.activo.history' in self.env:
                        still_assigned = self.env['hr.llave.activo.history'].search_count([
                            ('llave_id', '=', llave.id),
                            ('received_date', '=', False),
                        ])
                    if still_assigned == 0:
                        llave_vals['state'] = 'available'

                if llave_vals:
                    llave.write(llave_vals)

                self._marcar_llave_devuelta_en_indumentaria(llave=llave)

    # ==========================================================
    # SECCIÓN EXCLUSIVA DE ACTIVOS ASIGNADOS
    # ==========================================================
    def _get_origin_location_for_item(self, employee, item):
        if 'location_id' in item._fields and item.location_id:
            return item.location_id.id

        if 'hr.entrega.activo.line' not in self.env or not employee:
            return False

        EntregaLine = self.env['hr.entrega.activo.line']
        domain = [('entrega_id.employee_id', '=', employee.id)]
        if 'product_id' in item._fields and item.product_id:
            domain.append(('product_id', '=', item.product_id.id))
        if 'tipo_activo' in item._fields and item.tipo_activo:
            domain.append(('tipo_activo', '=', item.tipo_activo))

        if 'fecha_entrega' in item._fields and item.fecha_entrega:
            exact_match = EntregaLine.search(
                domain + [('entrega_id.delivery_date', '=', item.fecha_entrega)],
                order='id desc',
                limit=1,
            )
            if exact_match and exact_match.location_id:
                return exact_match.location_id.id

        fallback_match = EntregaLine.search(domain, order='id desc', limit=1)
        if fallback_match and fallback_match.location_id:
            return fallback_match.location_id.id

        return False

    def _get_fallback_internal_location(self, picking_type=None):
        self.ensure_one()
        for line in self.line_ids:
            if line.location_dest_id and line.location_dest_id.usage == 'internal':
                return line.location_dest_id
        if picking_type and picking_type.default_location_dest_id and picking_type.default_location_dest_id.usage == 'internal':
            return picking_type.default_location_dest_id
        internal_loc = self.env['stock.location'].search([
            ('usage', '=', 'internal'),
            ('company_id', 'in', (self.env.company.id, False)),
        ], limit=1)
        if not internal_loc:
            internal_loc = self.env['stock.location'].search([('usage', '=', 'internal')], limit=1)
        return internal_loc

    def _prepare_line_vals_list(self, employee):
        if not employee:
            return []
        line_model = self.env['hr.employee.indumentaria.line']
        base_domain = [('employee_id', '=', employee.id)]
        asignados = line_model.browse()

        if 'state' in line_model._fields:
            delivered_records = line_model.search(base_domain + [('state', '=', 'delivered')])
            if delivered_records:
                asignados = delivered_records
            else:
                state_field = line_model._fields['state']
                valid_keys = []
                if callable(state_field.selection):
                    selection_list = state_field.selection(line_model)
                else:
                    selection_list = state_field.selection or []
                for key, _label in selection_list:
                    if key not in ('cancel', 'cancelled', 'draft', 'annulled', 'returned', 'devuelto'):
                        valid_keys.append(key)
                if valid_keys:
                    asignados = line_model.search(base_domain + [('state', 'in', valid_keys)])
        else:
            asignados = line_model.search(base_domain)

        vals_list = []
        for item in asignados:
            raw_tipo = item.tipo_activo if ('tipo_activo' in item._fields and item.tipo_activo) else False
            tipo_val = False
            if raw_tipo:
                selection_dict = dict(item._fields['tipo_activo'].selection)
                tipo_val = selection_dict.get(raw_tipo, raw_tipo)

            prod_name = (
                item.product_id.display_name
                if ('product_id' in item._fields and item.product_id)
                else ''
            )
            obs_txt = item.observaciones if ('observaciones' in item._fields and item.observaciones) else ''

            texto_revision = " ".join([
                str(raw_tipo or ''),
                str(tipo_val or ''),
                str(prod_name or ''),
                str(obs_txt or ''),
            ]).lower()

            if 'llave' in texto_revision or 'key' in texto_revision or 'gavetero' in texto_revision:
                continue

            product_id_val = item.product_id.id if ('product_id' in item._fields and item.product_id) else False
            talla_val = item.talla if 'talla' in item._fields else False
            color_val = item.color if 'color' in item._fields else False
            cant_entregada = max(0.0, item.quantity or 0.0) if 'quantity' in item._fields else 0.0
            cant_recibida = cant_entregada if cant_entregada > 0.0 else 1.0
            obs_line_val = item.observaciones if 'observaciones' in item._fields else False
            loc_dest_id_val = self._get_origin_location_for_item(employee, item)

            vals_list.append({
                'location_dest_id': loc_dest_id_val,
                'product_id': product_id_val,
                'tipo': tipo_val,
                'talla': talla_val,
                'color': color_val,
                'cantidad_entregada': cant_entregada,
                'cantidad_recibida': cant_recibida,
                'estado_entrega': 'usado_buen_estado',
                'observaciones': obs_line_val,
            })
        return vals_list

    def _cargar_activos_empleado(self, employee):
        self.ensure_one()
        self.line_ids = [(5, 0, 0)] + [
            (0, 0, vals) for vals in self._prepare_line_vals_list(employee)
        ]

    def _has_pending_deliveries_for_employee(self, employee):
        self.ensure_one()
        if not employee:
            return True

        if self.line_ids or self.llave_line_ids:
            return True

        if 'hr.entrega.activo' in self.env:
            Entrega = self.env['hr.entrega.activo']
            domain = [('employee_id', '=', employee.id)]
            if 'state' in Entrega._fields:
                domain.append(('state', '=', 'delivered'))
            if 'reception_id' in Entrega._fields:
                domain.append(('reception_id', '=', False))
            if Entrega.search_count(domain) > 0:
                return True

        return False

    def _marcar_indumentaria_devuelta(self, lines_to_update=None):
        self.ensure_one()
        if not self.employee_id or 'hr.employee.indumentaria.line' not in self.env:
            return

        IndumentariaLine = self.env['hr.employee.indumentaria.line']
        reception_dt = self.reception_date or fields.Date.context_today(self)
        updated_lines = IndumentariaLine.browse()
        target_lines = lines_to_update if lines_to_update is not None else self.line_ids

        for line in target_lines:
            domain = [('employee_id', '=', self.employee_id.id)]
            if line.product_id and 'product_id' in IndumentariaLine._fields:
                domain.append(('product_id', '=', line.product_id.id))
            if line.talla and 'talla' in IndumentariaLine._fields:
                domain.append(('talla', '=', line.talla))
            if line.color and 'color' in IndumentariaLine._fields:
                domain.append(('color', '=', line.color))

            candidates = IndumentariaLine.search(domain, order='id asc')
            if not candidates and line.product_id and 'product_id' in IndumentariaLine._fields:
                candidates = IndumentariaLine.search([
                    ('employee_id', '=', self.employee_id.id),
                    ('product_id', '=', line.product_id.id),
                ], order='id asc')

            target = candidates.filtered(lambda l: l.id not in updated_lines.ids and l.state != 'returned')[:1]
            if not target:
                target = candidates.filtered(lambda l: l.id not in updated_lines.ids)[:1]

            if target:
                vals = {}
                if 'fecha_reposicion' in IndumentariaLine._fields:
                    vals['fecha_reposicion'] = reception_dt
                if 'state' in IndumentariaLine._fields:
                    vals['state'] = 'returned'
                if vals:
                    target.write(vals)
                    updated_lines |= target

    def _check_already_processed(self):
        self.ensure_one()
        if self.state == 'received' or self.picking_id or self.picking_ids:
            raise UserError(
                f"La recepción '{self.name}' ya fue procesada anteriormente y no puede ejecutarse más de una vez."
            )

    def _vincular_entregas_recibidas(self, lines_to_receive=None):
        self.ensure_one()
        if not self.employee_id or 'hr.entrega.activo' not in self.env:
            return

        Entrega = self.env['hr.entrega.activo']
        domain = [('employee_id', '=', self.employee_id.id)]
        if 'state' in Entrega._fields:
            domain.append(('state', '=', 'delivered'))
        if 'reception_id' in Entrega._fields:
            domain.append(('reception_id', '=', False))

        entregas = Entrega.search(domain)
        if not entregas:
            return

        if 'reception_id' in Entrega._fields:
            entregas.write({'reception_id': self.id})

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for rec in self:
            rec._cargar_activos_empleado(rec.employee_id)
            rec._cargar_llaves_empleado(rec.employee_id)
            if rec.employee_id and not rec._has_pending_deliveries_for_employee(rec.employee_id):
                return {
                    'warning': {
                        'title': 'Sin órdenes de entrega pendientes',
                        'message': (
                            f"El empleado '{rec.employee_id.display_name}' no tiene órdenes de entrega "
                            "pendientes (sus entregas ya fueron devueltas o no cuenta con asignaciones activas)."
                        ),
                    }
                }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name') in (False, 'New', 'Nuevo'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('hr.recepcion.activo')
                    or 'Nuevo'
                )
            if vals.get('employee_id'):
                emp = self.env['hr.employee'].browse(vals['employee_id'])
                if not vals.get('line_ids'):
                    vals['line_ids'] = [
                        (0, 0, line_vals)
                        for line_vals in self._prepare_line_vals_list(emp)
                    ]
                if not vals.get('llave_line_ids'):
                    vals['llave_line_ids'] = [
                        (0, 0, llave_vals)
                        for llave_vals in self._prepare_llave_line_vals_list(emp)
                    ]
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.context.get('allow_received_write'):
            for rec in self:
                if rec.state == 'received':
                    raise UserError(
                        f"La recepción '{rec.name}' ya fue marcada como Recibido y es de solo lectura."
                    )
        return super().write(vals)

    def unlink(self):
        for rec in self:
            if rec.state == 'received':
                raise UserError(
                    f"No puedes eliminar la recepción '{rec.name}' porque ya está en estado Recibido."
                )
        return super().unlink()

    def _create_and_validate_picking(self, picking_type, location_src, location_dest, lines_group, partner):
        self.ensure_one()
        picking_company_id = (
            location_dest.company_id.id
            or (picking_type.warehouse_id.company_id.id if picking_type.warehouse_id else False)
            or picking_type.company_id.id
            or self.env.company.id
        )

        move_vals = []
        for line in lines_group:
            qty = line.cantidad_recibida
            if not qty or qty <= 0:
                continue

            prod = line.product_id
            move_vals.append((0, 0, {
                'product_id': prod.id,
                'product_uom_qty': qty,
                'product_uom': prod.uom_id.id,
                'location_id': location_src.id,
                'location_dest_id': location_dest.id,
                'company_id': picking_company_id,
            }))

        if not move_vals:
            return self.env['stock.picking']

        picking = self.env['stock.picking'].create({
            'partner_id': partner.id if partner else False,
            'picking_type_id': picking_type.id,
            'location_id': location_src.id,
            'location_dest_id': location_dest.id,
            'origin': self.name,
            'company_id': picking_company_id,
            'move_ids': move_vals,
        })

        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            for move_line in move.move_line_ids:
                if not move_line.quantity:
                    move_line.quantity = move_line.product_uom_qty
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        return picking

    def action_marcar_recibido(self):
        self.ensure_one()
        rec = self

        if not rec.employee_id:
            raise UserError('Debes seleccionar un Empleado antes de marcar como Recibido.')

        rec._check_already_processed()

        if rec.name in (False, 'New', 'Nuevo'):
            seq = self.env['ir.sequence'].next_by_code('hr.recepcion.activo')
            if seq:
                rec.name = seq

        source_vals = rec._prepare_line_vals_list(rec.employee_id)
        if not rec.line_ids and source_vals:
            rec.write({
                'line_ids': [(0, 0, line_vals) for line_vals in source_vals]
            })
        elif len(rec.line_ids) == len(source_vals):
            for line, src in zip(rec.line_ids, source_vals):
                fix_vals = {}
                if not line.location_dest_id and src.get('location_dest_id'):
                    fix_vals['location_dest_id'] = src['location_dest_id']
                if not line.product_id and src.get('product_id'):
                    fix_vals['product_id'] = src['product_id']
                if not line.tipo and src['tipo']:
                    fix_vals['tipo'] = src['tipo']
                if not line.talla and src['talla']:
                    fix_vals['talla'] = src['talla']
                if not line.color and src['color']:
                    fix_vals['color'] = src['color']
                if not line.cantidad_entregada and src['cantidad_entregada']:
                    fix_vals['cantidad_entregada'] = src['cantidad_entregada']
                if (line.cantidad_recibida or 0.0) <= 0.0 and src.get('cantidad_recibida'):
                    fix_vals['cantidad_recibida'] = src['cantidad_recibida']
                if not line.estado_entrega and src.get('estado_entrega'):
                    fix_vals['estado_entrega'] = src['estado_entrega']
                if not line.observaciones and src['observaciones']:
                    fix_vals['observaciones'] = src['observaciones']
                if fix_vals:
                    line.write(fix_vals)

        if not rec.line_ids and not rec.llave_line_ids:
            raise UserError('No hay líneas de activos ni llaves para recibir.')

        rec._check_already_processed()

        lines_to_receive = self.env['hr.recepcion.activo.line']
        for line in rec.line_ids:
            qty_recibida = line.cantidad_recibida or 0.0
            qty_entregada = line.cantidad_entregada or 0.0

            if qty_recibida < 0.0 or qty_entregada < 0.0:
                raise UserError(
                    f"No se permiten números negativos en las cantidades para '{line.product_id.display_name or line.tipo or 'Activo'}'."
                )
            if not line.estado_entrega:
                raise UserError(
                    f"Debes seleccionar el 'Estado de Entrega' para el artículo '{line.product_id.display_name or line.tipo or 'Activo'}'."
                )
            if qty_recibida > qty_entregada:
                raise UserError(
                    f"La cantidad recibida ({qty_recibida}) para '{line.product_id.display_name or line.tipo or 'Activo'}' "
                    f"no puede ser mayor que la cantidad entregada ({qty_entregada})."
                )
            if line.estado_entrega == 'no_se_entrego' and qty_recibida <= 0.0:
                continue

            if qty_recibida <= 0.0:
                continue

            if not line.product_id:
                raise UserError(
                    "Una de las líneas con cantidad recibida mayor a cero no tiene un Artículo/Producto asociado para generar la recepción de inventario."
                )
            prod = line.product_id
            if prod.type == 'consu' and not getattr(prod, 'is_storable', False):
                raise UserError(
                    f"El producto '{prod.display_name}' es consumible y no es válido para recepciones de inventario almacenables."
                )
            if prod.company_id and prod.company_id != rec.env.company:
                raise UserError(
                    f"El producto '{prod.display_name}' pertenece a otra compañía ({prod.company_id.display_name})."
                )
            lines_to_receive |= line

        rec._procesar_recepcion_llaves()

        created_pickings = self.env['stock.picking']
        if lines_to_receive:
            picking_type = self.env['stock.picking.type'].search([
                ('code', '=', 'incoming'),
                ('warehouse_id.company_id', '=', rec.env.company.id),
            ], limit=1)
            if not picking_type:
                picking_type = self.env['stock.picking.type'].search([('code', '=', 'incoming')], limit=1)
            if not picking_type:
                raise UserError('No se encontró un Tipo de Operación de tipo Recepción (incoming) en Inventario.')

            fallback_dest = rec._get_fallback_internal_location(picking_type)
            if not fallback_dest:
                raise UserError('No se encontró una ubicación interna de destino en Inventario.')

            location_src = self.env.ref('stock.stock_location_suppliers', raise_if_not_found=False)
            if not location_src or location_src.usage == 'internal':
                location_src = self.env['stock.location'].search(
                    [('usage', 'in', ('supplier', 'customer', 'inventory'))],
                    limit=1,
                )
            if not location_src:
                raise UserError('No se encontró una ubicación de origen no interna para generar la recepción.')

            grouped_lines = {}
            ordered_dest_ids = []
            for line in lines_to_receive:
                line_dest = (
                    line.location_dest_id
                    if (line.location_dest_id and line.location_dest_id.usage == 'internal')
                    else fallback_dest
                )
                if not line.location_dest_id:
                    line.write({'location_dest_id': line_dest.id})
                if line_dest.id not in grouped_lines:
                    grouped_lines[line_dest.id] = {
                        'location': line_dest,
                        'lines': [],
                    }
                    ordered_dest_ids.append(line_dest.id)
                grouped_lines[line_dest.id]['lines'].append(line)

            partner = rec.employee_id.work_contact_id or rec.employee_id.user_id.partner_id
            for dest_id in ordered_dest_ids:
                group = grouped_lines[dest_id]
                picking = rec._create_and_validate_picking(
                    picking_type=picking_type,
                    location_src=location_src,
                    location_dest=group['location'],
                    lines_group=group['lines'],
                    partner=partner,
                )
                created_pickings |= picking

        rec._marcar_indumentaria_devuelta(lines_to_update=lines_to_receive)
        rec._vincular_entregas_recibidas(lines_to_receive=lines_to_receive)

        rec.with_context(allow_received_write=True).write({
            'state': 'received',
            'picking_id': created_pickings[0].id if created_pickings else False,
            'picking_ids': [(6, 0, created_pickings.ids)],
        })

        return True

    def _get_related_pickings(self):
        self.ensure_one()
        pickings = self.picking_ids
        if self.picking_id and self.picking_id not in pickings:
            pickings |= self.picking_id
        if not pickings and self.name and self.name != 'Nuevo':
            pickings = self.env['stock.picking'].search([('origin', '=', self.name)])
        return pickings

    def action_ver_entregas(self):
        self.ensure_one()
        entregas = self._get_grouped_entregas()

        if len(entregas) == 1:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Entregas',
                'res_model': 'hr.entrega.activo',
                'res_id': entregas.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return {
            'type': 'ir.actions.act_window',
            'name': 'Entregas',
            'res_model': 'hr.entrega.activo',
            'view_mode': 'list,form',
            'domain': [('id', 'in', entregas.ids)],
            'target': 'current',
        }

    def action_ver_recepciones(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_no_one'):
            raise UserError('Este botón solo está disponible en modo desarrollador.')
        pickings = self._get_related_pickings()
        if not pickings:
            raise UserError('Este registro aún no tiene una recepción de inventario generada.')
        if len(pickings) == 1:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Recepciones',
                'res_model': 'stock.picking',
                'res_id': pickings.id,
                'view_mode': 'form',
                'views': [(False, 'form')],
                'target': 'current',
            }
        return {
            'type': 'ir.actions.act_window',
            'name': 'Recepciones',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', pickings.ids)],
            'target': 'current',
        }

    def _build_reception_report_action(self, tipo_activo):
        self.ensure_one()
        if tipo_activo == 'uniforme':
            matched_lines = self.line_ids.filtered(
                lambda l: (l.tipo or '').strip().lower() == 'uniforme'
                or (l.product_id and getattr(l.product_id, 'is_uniforme', False))
            )
            report_xml_id = 'hr_employee_cm.action_report_recepcion_uniforme_cm'
            etiqueta = 'Uniforme'
        else:
            matched_lines = self.line_ids.filtered(
                lambda l: (l.tipo or '').strip().lower() == 'epp'
                or (l.product_id and getattr(l.product_id, 'is_epp', False))
            )
            report_xml_id = 'hr_employee_cm.action_report_recepcion_epp_cm'
            etiqueta = 'EPP'

        if not matched_lines and not self.llave_line_ids:
            raise UserError(f'Esta recepción no contiene activos de tipo {etiqueta}.')

        report = self.env.ref(report_xml_id, raise_if_not_found=False)
        if not report:
            raise UserError(f'No se encontró el reporte PDF configurado para {etiqueta}.')

        return report.report_action(self)

    def action_receive_uniforme(self):
        self.ensure_one()
        return self._build_reception_report_action('uniforme')

    def action_receive_epp(self):
        self.ensure_one()
        return self._build_reception_report_action('epp')


class HrRecepcionActivoLlaveLine(models.Model):
    _name = 'hr.recepcion.activo.llave.line'
    _description = 'Línea de Recepción de Llaves'

    recepcion_id = fields.Many2one(
        comodel_name='hr.recepcion.activo',
        string='Recepción',
        ondelete='cascade',
        required=True,
    )
    llave_id = fields.Many2one(
        comodel_name='hr.llave.activo',
        string='Nombre de llave',
        required=True,
    )
    llave_station = fields.Char(
        string='Estación',
        related='llave_id.station',
        readonly=True,
    )
    llave_estado = fields.Selection(
        [
            ('entregado', 'Entregado'),
            ('no_entregado', 'No entregado'),
        ],
        string='Estado',
        default='entregado',
        required=True,
    )

    def write(self, vals):
        if not self.env.context.get('allow_received_write'):
            for line in self:
                if line.recepcion_id.state == 'received':
                    raise UserError(
                        "No puedes modificar líneas de llaves de una recepción que ya está en estado Recibido."
                    )
        return super().write(vals)

    def unlink(self):
        for line in self:
            if line.recepcion_id.state == 'received':
                raise UserError(
                    "No puedes eliminar líneas de llaves de una recepción que ya está en estado Recibido."
                )
        return super().unlink()


class HrRecepcionActivoLine(models.Model):
    _name = 'hr.recepcion.activo.line'
    _description = 'Línea de Recepción de Activos'

    recepcion_id = fields.Many2one(
        comodel_name='hr.recepcion.activo',
        string='Recepción',
        ondelete='cascade',
        required=True,
    )
    location_dest_id = fields.Many2one(
        comodel_name='stock.location',
        string='Ubicación de destino',
        domain="[('usage', '=', 'internal')]",
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Artículo',
    )
    tipo = fields.Char(string='Tipo')
    talla = fields.Char(string='Talla')
    color = fields.Char(string='Color')
    cantidad_entregada = fields.Float(string='Cantidad Entregada')
    cantidad_recibida = fields.Float(string='Cantidad recibida')
    estado_entrega = fields.Selection(
        [
            ('usado_buen_estado', 'Usado en buen estado'),
            ('usado_mal_estado', 'Usado mal estado'),
            ('no_se_entrego', 'No se entregó'),
        ],
        string='Estado de Entrega',
        default='usado_buen_estado',
        required=True,
        copy=False,
    )
    observaciones = fields.Char(string='Observaciones')
    observaciones_recepcion = fields.Char(string='OBSERVACIONES', copy=False)

    @api.constrains('cantidad_recibida', 'cantidad_entregada')
    def _check_non_negative_quantities(self):
        for line in self:
            if (line.cantidad_recibida or 0.0) < 0.0 or (line.cantidad_entregada or 0.0) < 0.0:
                raise UserError(
                    "Las cantidades entregada y recibida no pueden ser números negativos."
                )

    def write(self, vals):
        if not self.env.context.get('allow_received_write'):
            for line in self:
                if line.recepcion_id.state == 'received':
                    raise UserError(
                        "No puedes modificar líneas de una recepción que ya está en estado Recibido."
                    )
        return super().write(vals)

    def unlink(self):
        for line in self:
            if line.recepcion_id.state == 'received':
                raise UserError(
                    "No puedes eliminar líneas de una recepción que ya está en estado Recibido."
                )
        return super().unlink()