from odoo import api, fields, models
from odoo.exceptions import UserError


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
    is_developer = fields.Boolean(
        compute='_compute_is_developer',
        string='Es modo desarrollador',
    )

    @api.depends_context('uid', 'debug')
    def _compute_is_developer(self):
        is_dev = bool(self.env.context.get('debug')) or self.env.user.has_group('base.group_no_one')
        for rec in self:
            rec.is_developer = is_dev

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
                    if key not in ('cancel', 'cancelled', 'draft', 'annulled'):
                        valid_keys.append(key)
                if valid_keys:
                    asignados = line_model.search(base_domain + [('state', 'in', valid_keys)])
                if not asignados:
                    asignados = line_model.search(base_domain)
        else:
            asignados = line_model.search(base_domain)

        vals_list = []
        for item in asignados:
            tipo_val = False
            if 'tipo_activo' in item._fields and item.tipo_activo:
                selection_dict = dict(item._fields['tipo_activo'].selection)
                tipo_val = selection_dict.get(item.tipo_activo, item.tipo_activo)

            product_id_val = item.product_id.id if ('product_id' in item._fields and item.product_id) else False
            talla_val = item.talla if 'talla' in item._fields else False
            color_val = item.color if 'color' in item._fields else False
            cant_entregada = item.quantity if 'quantity' in item._fields else 0.0
            obs_line_val = item.observaciones if 'observaciones' in item._fields else False
            loc_dest_id_val = self._get_origin_location_for_item(employee, item)

            vals_list.append({
                'location_dest_id': loc_dest_id_val,
                'product_id': product_id_val,
                'tipo': tipo_val,
                'talla': talla_val,
                'color': color_val,
                'cantidad_entregada': cant_entregada,
                'cantidad_recibida': 0.0,
                'observaciones': obs_line_val,
            })
        return vals_list

    def _check_already_processed(self):
        self.ensure_one()
        if self.state == 'received' or self.picking_id or self.picking_ids:
            raise UserError(
                f"La recepción '{self.name}' ya fue procesada anteriormente y no puede ejecutarse más de una vez."
            )

        if not self.employee_id:
            return

        prev_receptions = self.search([
            ('id', '!=', self.id),
            ('employee_id', '=', self.employee_id.id),
            ('state', '=', 'received'),
        ])
        if not prev_receptions:
            return

        already_received_keys = set()
        for prev in prev_receptions:
            for prev_line in prev.line_ids:
                key = (
                    prev_line.product_id.id or False,
                    (prev_line.talla or '').strip(),
                    (prev_line.color or '').strip(),
                )
                already_received_keys.add(key)

        duplicates = []
        for line in self.line_ids:
            key = (
                line.product_id.id or False,
                (line.talla or '').strip(),
                (line.color or '').strip(),
            )
            if key in already_received_keys:
                label = line.product_id.display_name or line.tipo or 'Activo'
                if line.talla:
                    label = f"{label} ({line.talla})"
                if label not in duplicates:
                    duplicates.append(label)

        if duplicates:
            raise UserError(
                "Los siguientes activos ya fueron recibidos en una recepción procesada anteriormente para este empleado y no pueden procesarse de nuevo:\n- "
                + "\n- ".join(duplicates)
            )

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for rec in self:
            rec.line_ids = [(5, 0, 0)] + [
                (0, 0, vals) for vals in rec._prepare_line_vals_list(rec.employee_id)
            ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name') in (False, 'New', 'Nuevo'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('hr.recepcion.activo')
                    or 'Nuevo'
                )
            if vals.get('employee_id') and not vals.get('line_ids'):
                emp = self.env['hr.employee'].browse(vals['employee_id'])
                vals['line_ids'] = [
                    (0, 0, line_vals)
                    for line_vals in self._prepare_line_vals_list(emp)
                ]
        return super().create(vals_list)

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
            if line.cantidad_recibida and line.cantidad_recibida > 0:
                qty = line.cantidad_recibida
            elif line.cantidad_entregada and line.cantidad_entregada > 0:
                qty = line.cantidad_entregada
            else:
                qty = 1.0

            prod = line.product_id
            move_vals.append((0, 0, {
                'product_id': prod.id,
                'product_uom_qty': qty,
                'product_uom': prod.uom_id.id,
                'location_id': location_src.id,
                'location_dest_id': location_dest.id,
                'company_id': picking_company_id,
            }))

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
                if not line.observaciones and src['observaciones']:
                    fix_vals['observaciones'] = src['observaciones']
                if fix_vals:
                    line.write(fix_vals)

        if not rec.line_ids:
            raise UserError('No hay líneas de activos para recibir.')

        rec._check_already_processed()

        for line in rec.line_ids:
            if not line.product_id:
                raise UserError(
                    "Una de las líneas no tiene un Artículo/Producto asociado para generar la recepción de inventario."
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
        for line in rec.line_ids:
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
        created_pickings = self.env['stock.picking']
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

        rec.write({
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
    observaciones = fields.Char(string='Observaciones')
    observaciones_recepcion = fields.Char(string='OBSERVACIONES', copy=False)