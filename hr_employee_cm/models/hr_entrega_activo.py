from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class HrEntregaActivo(models.Model):
    _name = 'hr.entrega.activo'
    _inherit = ['mail.thread']
    _description = 'Entrega de Activos'
    _order = 'id desc'

    name = fields.Char(
        string='Número',
        required=True,
        copy=False,
        readonly=True,
        default='Nuevo',
        tracking=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Borrador'),
            ('delivered', 'Entregado'),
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
    delivered_by_id = fields.Many2one(
        comodel_name='res.users',
        string='Entregado por',
        default=lambda self: self.env.user,
        readonly=True,
        required=True,
        tracking=True,
    )
    picking_type_id = fields.Many2one(
        comodel_name='stock.picking.type',
        string='Tipo de operación',
        tracking=True,
    )
    delivery_date = fields.Date(
        string='Fecha de Entrega',
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    picking_id = fields.Many2one(
        comodel_name='stock.picking',
        string='Transferencia de Inventario Principal',
        readonly=True,
        copy=False,
    )
    picking_ids = fields.Many2many(
        comodel_name='stock.picking',
        string='Transferencias de Inventario',
        readonly=True,
        copy=False,
    )
    picking_count = fields.Integer(
        string='Entregas',
        compute='_compute_picking_count',
    )
    line_ids = fields.One2many(
        comodel_name='hr.entrega.activo.line',
        inverse_name='entrega_id',
        string='Activos',
    )
    observaciones = fields.Text(string='Observaciones', tracking=True)
    show_debug_deliveries = fields.Boolean(
        compute='_compute_show_debug_deliveries',
    )

    def _user_is_activos_th_admin(self):
        user = self.env.user
        if not user:
            return False
        ResGroups = self.env['res.groups'].sudo()
        domain = [('name', 'ilike', 'Administrador')]
        if 'privilege_id' in ResGroups._fields:
            domain.append(('privilege_id.name', 'ilike', 'Activos TH'))
        elif 'category_id' in ResGroups._fields:
            domain.append(('category_id.name', 'ilike', 'Activos TH'))
        admin_groups = ResGroups.search(domain)
        return any(user.id in grp.user_ids.ids for grp in admin_groups)

    def _compute_show_debug_deliveries(self):
        is_debug = bool(self.env.context.get('debug')) or self.env.user.has_group('base.group_no_one')
        is_th_admin = self._user_is_activos_th_admin()
        can_see = bool(is_debug and is_th_admin)
        for rec in self:
            rec.show_debug_deliveries = can_see

    def _get_related_pickings(self):
        self.ensure_one()
        Picking = self.env['stock.picking']
        pickings = self.picking_ids
        if self.picking_id and self.picking_id not in pickings:
            pickings |= self.picking_id
        if self.name and self.name != 'Nuevo':
            by_origin = Picking.search([
                ('origin', 'in', [self.name, self._get_picking_origin()])
            ])
            pickings |= by_origin
        return pickings

    @api.depends('picking_id', 'picking_ids', 'name')
    def _compute_picking_count(self):
        for rec in self:
            rec.picking_count = len(rec._get_related_pickings())

    def _get_picking_origin(self):
        self.ensure_one()
        raw_name = (self.name or '').strip()
        if not raw_name or raw_name == 'Nuevo':
            return 'Entrega de activos mediante'
        if '-' in raw_name:
            correlativo = raw_name.split('-', 1)[1].strip()
            return f'Entrega de activos mediante número-{correlativo}'
        return f'Entrega de activos mediante número-{raw_name}'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') in ('New', 'Nuevo'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('hr.entrega.activo')
                    or 'Nuevo'
                )
        return super().create(vals_list)

    def _get_picking_type(self, location=False):
        self.ensure_one()
        if self.picking_type_id:
            return self.picking_type_id
        if location and location.warehouse_id and location.warehouse_id.out_type_id:
            return location.warehouse_id.out_type_id
        picking_type = self.env['stock.picking.type'].search(
            [('code', '=', 'outgoing')], limit=1
        )
        if not picking_type:
            raise UserError(
                'No se encontró un tipo de operación de salida configurado en Inventario.'
            )
        return picking_type

    def _get_dest_location(self, picking_type):
        self.ensure_one()
        dest_loc = False
        if picking_type.default_location_dest_id and picking_type.default_location_dest_id.usage != 'internal':
            dest_loc = picking_type.default_location_dest_id
        if not dest_loc:
            dest_loc = self.env.ref('stock.stock_location_customers', raise_if_not_found=False)
        if not dest_loc or dest_loc.usage == 'internal':
            dest_loc = self.env['stock.location'].search(
                [('usage', 'in', ('customer', 'supplier', 'inventory'))],
                limit=1,
            )
        if not dest_loc:
            raise UserError('No se pudo determinar una ubicación de destino no interna para la entrega.')
        return dest_loc

    def _create_inventory_picking(self):
        self.ensure_one()
        if self.picking_ids:
            return self.picking_ids
        if self.picking_id:
            return self.picking_id
        if not self.line_ids:
            return self.env['stock.picking']

        Quant = self.env['stock.quant']
        lines_by_location = {}

        for line in self.line_ids:
            if not line.location_id:
                raise UserError(
                    f"Debe seleccionar una ubicación de origen en la línea del artículo '{line.product_id.display_name}'."
                )
            if line.location_id.usage != 'internal':
                raise UserError(
                    f"La ubicación de origen '{line.location_id.display_name}' debe ser de tipo Interna para disminuir la cantidad a la mano."
                )
            if line.quantity <= 0:
                raise UserError('La cantidad entregada debe ser mayor a cero.')

            quants = Quant.search([
                ('location_id', 'child_of', line.location_id.id),
                ('product_id', '=', line.product_id.id),
            ])
            available_qty = sum(quants.mapped('quantity'))
            if available_qty < line.quantity:
                raise UserError(
                    f"No hay suficiente existencia de '{line.product_id.display_name}' en "
                    f"'{line.location_id.display_name}'. Disponible: {available_qty}, solicitado: {line.quantity}."
                )

            lines_by_location.setdefault(line.location_id.id, []).append(line)

        picking_model = self.env['stock.picking']
        move_model = self.env['stock.move']
        now_dt = fields.Datetime.now()
        origin_label = self._get_picking_origin()
        partner_id = (
            self.employee_id.work_contact_id.id
            if 'work_contact_id' in self.employee_id._fields and self.employee_id.work_contact_id
            else False
        )

        created_pickings = picking_model.browse()

        for location_id, loc_lines in lines_by_location.items():
            location = self.env['stock.location'].browse(location_id)
            picking_type = self._get_picking_type(location)
            dest_location = self._get_dest_location(picking_type)

            picking = picking_model.create({
                'picking_type_id': picking_type.id,
                'location_id': location.id,
                'location_dest_id': dest_location.id,
                'scheduled_date': now_dt,
                'origin': origin_label,
                'partner_id': partner_id,
            })

            for line in loc_lines:
                move_model.create({
                    'picking_id': picking.id,
                    'picking_type_id': picking_type.id,
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.quantity,
                    'product_uom': line.product_id.uom_id.id,
                    'location_id': location.id,
                    'location_dest_id': dest_location.id,
                    'date': now_dt,
                })

            picking.action_confirm()
            picking.action_assign()
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
                for move_line in move.move_line_ids:
                    if not move_line.quantity:
                        move_line.quantity = move_line.product_uom_qty
            picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()

            created_pickings |= picking

        self.write({
            'picking_id': created_pickings[0].id if created_pickings else False,
            'picking_ids': [(6, 0, created_pickings.ids)],
        })
        return created_pickings

    def _validate_no_duplicate_products(self):
        self.ensure_one()
        if not self.employee_id or not self.line_ids:
            return

        seen_in_delivery = set()
        existing_product_ids = set(self.employee_id.indumentaria_line_ids.mapped('product_id').ids)
        emp_name = self.employee_id.name or ''

        for line in self.line_ids:
            prod_id = line.product_id.id
            if not prod_id:
                continue
            if prod_id in seen_in_delivery or prod_id in existing_product_ids:
                raise UserError(
                    f"El producto ya fue entregado al empleado {emp_name}"
                )
            seen_in_delivery.add(prod_id)

    def _sync_lines_to_employee(self):
        self.ensure_one()
        if not self.employee_id or not self.line_ids:
            return

        IndLine = self.env['hr.employee.indumentaria.line']
        delivery_dt = self.delivery_date or fields.Date.context_today(self)

        for line in self.line_ids:
            vals = {
                'employee_id': self.employee_id.id,
                'location_id': line.location_id.id if line.location_id else False,
                'tipo_activo': line.tipo_activo,
                'product_id': line.product_id.id,
                'color': line.color or '',
                'quantity': line.quantity,
                'fecha_entrega': delivery_dt,
                'observaciones': self.observaciones or '',
                'state': 'delivered',
            }
            IndLine.create(vals)

    def _build_report_action_for_entrega(self):
        self.ensure_one()
        delivered_lines = self.line_ids
        has_uniforme = any(l.tipo_activo == 'uniforme' for l in delivered_lines)
        has_epp = any(l.tipo_activo == 'epp' for l in delivered_lines)

        ctx = dict(
            self.env.context,
            entrega_id=self.id,
            entrega_line_ids=delivered_lines.ids,
            uniforme_line_ids=delivered_lines.filtered(lambda l: l.tipo_activo == 'uniforme').ids,
            epp_line_ids=delivered_lines.filtered(lambda l: l.tipo_activo == 'epp').ids,
            uniforme_product_ids=delivered_lines.filtered(lambda l: l.tipo_activo == 'uniforme').mapped('product_id').ids,
            epp_product_ids=delivered_lines.filtered(lambda l: l.tipo_activo == 'epp').mapped('product_id').ids,
        )

        report_uniforme = (
            self.env.ref('hr_employee_cm.action_report_indumentaria_cm', raise_if_not_found=False)
            if has_uniforme
            else False
        )
        report_epp = (
            self.env.ref('hr_employee_cm.action_report_epp_cm', raise_if_not_found=False)
            if has_epp
            else False
        )

        actions = []
        if report_uniforme:
            actions.append(report_uniforme.with_context(ctx).report_action(self.employee_id))
        if report_epp:
            actions.append(report_epp.with_context(ctx).report_action(self.employee_id))

        if not actions:
            return False

        current_action = actions[-1]
        for prev_action in reversed(actions[:-1]):
            prev_action['next'] = current_action
            current_action = prev_action

        return current_action

    def action_marcar_entregado(self):
        for rec in self:
            rec.ensure_one()
            if not rec.employee_id.active:
                raise UserError(
                    'No se puede procesar la entrega de activos a un empleado archivado.'
                )
            if not rec.line_ids:
                raise UserError(
                    'Debe agregar al menos un activo antes de confirmar la entrega.'
                )
            if any(not line.location_id for line in rec.line_ids):
                raise UserError(
                    'Debe seleccionar una ubicación de origen en todas las líneas antes de confirmar la entrega.'
                )

            rec._validate_no_duplicate_products()
            pickings = rec._create_inventory_picking()
            rec._sync_lines_to_employee()
            rec.write({'state': 'delivered'})
            picking_names = ', '.join(pickings.mapped('name')) if pickings else ''
            rec.message_post(
                body=f'Marcado como Entregado. Entrega(s) generada(s) en Inventario ({picking_names}).'
            )

    def action_deliver_indumentaria(self):
        self.ensure_one()
        if not self.employee_id:
            return
        if self.state != 'delivered':
            self._validate_no_duplicate_products()
            self._sync_lines_to_employee()
        return self._build_report_action_for_entrega()

    def action_ver_picking(self):
        self.ensure_one()
        pickings = self._get_related_pickings()
        if len(pickings) == 1:
            return {
                'name': 'Entregas',
                'type': 'ir.actions.act_window',
                'res_model': 'stock.picking',
                'res_id': pickings.id,
                'view_mode': 'form',
                'target': 'current',
            }
        if pickings:
            return {
                'name': 'Entregas',
                'type': 'ir.actions.act_window',
                'res_model': 'stock.picking',
                'view_mode': 'list,form',
                'domain': [('id', 'in', pickings.ids)],
                'target': 'current',
            }
        action = self.env.ref('stock.action_picking_tree_outgoing', raise_if_not_found=False)
        domain = [('origin', '=', self._get_picking_origin())] if self.name and self.name != 'Nuevo' else [('id', '=', 0)]
        if action:
            res = action.read()[0]
            res['domain'] = domain
            return res
        return {
            'name': 'Entregas',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': domain,
            'target': 'current',
        }


class HrEntregaActivoLine(models.Model):
    _name = 'hr.entrega.activo.line'
    _description = 'Línea de Entrega de Activos'

    entrega_id = fields.Many2one(
        comodel_name='hr.entrega.activo',
        string='Entrega',
        ondelete='cascade',
        required=True,
    )
    location_id = fields.Many2one(
        comodel_name='stock.location',
        string='Ubicación de origen',
        domain="[('usage', '=', 'internal')]",
        required=True,
    )
    tipo_activo = fields.Selection(
        [
            ('uniforme', 'Uniforme'),
            ('epp', 'EPP'),
        ],
        string='Tipo Activo',
        required=True,
        default='uniforme',
    )
    allowed_product_ids = fields.Many2many(
        comodel_name='product.product',
        compute='_compute_allowed_product_ids',
        string='Artículos Permitidos',
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Artículo',
        required=True,
        domain="[('id', 'in', allowed_product_ids)]",
    )

    @api.depends('tipo_activo', 'location_id')
    def _compute_allowed_product_ids(self):
        Product = self.env['product.product']
        Quant = self.env['stock.quant']
        for line in self:
            location = line.location_id
            if not location:
                line.allowed_product_ids = Product.browse()
                continue

            quants = Quant.search([
                ('location_id', 'child_of', location.id),
                ('quantity', '>', 0),
            ])
            product_ids_in_location = quants.mapped('product_id').ids
            if not product_ids_in_location:
                line.allowed_product_ids = Product.browse()
                continue

            domain = [
                ('id', 'in', product_ids_in_location),
                ('is_talento_humano', '=', True),
            ]
            if line.tipo_activo == 'uniforme':
                domain.append(('is_uniforme', '=', True))
            elif line.tipo_activo == 'epp':
                domain.append(('is_epp', '=', True))

            line.allowed_product_ids = Product.search(domain)

    @api.onchange('location_id')
    def _onchange_location_id(self):
        for line in self:
            if line.product_id and line.product_id not in line.allowed_product_ids:
                line.product_id = False

    @api.onchange('tipo_activo')
    def _onchange_tipo_activo(self):
        for line in self:
            line.product_id = False

    @api.constrains('tipo_activo', 'product_id')
    def _check_tipo_activo_product(self):
        for line in self:
            if not line.product_id:
                continue
            if not line.product_id.is_talento_humano:
                raise ValidationError(
                    "El artículo seleccionado debe estar marcado como 'Para TH'."
                )
            if line.tipo_activo == 'uniforme' and not line.product_id.is_uniforme:
                raise ValidationError(
                    "El artículo seleccionado no está marcado como 'Uniforme'."
                )
            if line.tipo_activo == 'epp' and not line.product_id.is_epp:
                raise ValidationError(
                    "El artículo seleccionado no está marcado como 'EPP'."
                )

    talla = fields.Char(
        string='Talla',
        compute='_compute_talla',
        store=True,
    )
    color = fields.Char(
        string='Color',
        store=True,
    )
    quantity = fields.Float(
        string='Cantidad Entregada',
        default=1.0,
        required=True,
    )

    @api.onchange('product_id')
    def _onchange_product_id_color(self):
        for line in self:
            color_found = ''
            if line.product_id:
                for attr_val in line.product_id.product_template_attribute_value_ids:
                    attr_name = (attr_val.attribute_id.name or '').lower()
                    if 'color' in attr_name or 'colour' in attr_name:
                        color_found = attr_val.name
                        break
            line.color = color_found

    @api.depends('product_id', 'product_id.product_template_attribute_value_ids')
    def _compute_talla(self):
        for line in self:
            talla_found = ''
            if line.product_id:
                for attr_val in line.product_id.product_template_attribute_value_ids:
                    if 'talla' in (attr_val.attribute_id.name or '').lower():
                        talla_found = attr_val.name
                        break
            line.talla = talla_found