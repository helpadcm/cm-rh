# -- coding: utf-8 --
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class HrEmployeeIndumentariaLine(models.Model):
    _name = 'hr.employee.indumentaria.line'
    _description = 'Línea de Indumentaria de Empleado'

    employee_id = fields.Many2one('hr.employee', string='Empleado', required=True, ondelete='cascade')

    entrega_id = fields.Many2one(
        'hr.entrega.activo',
        string='Entrega',
        ondelete='set null',
        index=True,
    )

    location_id = fields.Many2one(
        'stock.location',
        string='Ubicación de origen',
        domain="[('usage', '=', 'internal')]"
    )

    tipo_activo = fields.Selection([
        ('uniforme', 'Uniforme'),
        ('epp', 'EPP'),
        ('llave', 'Llave'),
    ], string='Tipo de Activo', required=True, default='uniforme')

    allowed_product_ids = fields.Many2many(
        'product.product',
        compute='_compute_allowed_product_ids',
        string='Artículos Permitidos'
    )

    product_id = fields.Many2one(
        'product.product',
        string='Artículo',
        required=False,
        domain="[('id', 'in', allowed_product_ids)]"
    )

    llave_id = fields.Many2one(
        'hr.llave.activo',
        string='Llave'
    )

    articulo_display = fields.Char(
        string='Artículo',
        compute='_compute_articulo_display',
        store=True
    )

    @api.depends('tipo_activo', 'product_id', 'product_id.name', 'llave_id', 'llave_id.name')
    def _compute_articulo_display(self):
        for line in self:
            if line.tipo_activo == 'llave' and line.llave_id:
                line.articulo_display = line.llave_id.name
            elif line.product_id:
                line.articulo_display = line.product_id.display_name
            elif line.llave_id:
                line.articulo_display = line.llave_id.name
            else:
                line.articulo_display = False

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
                raise ValidationError("El artículo seleccionado debe estar marcado como 'Para TH'.")
            if line.tipo_activo == 'uniforme' and not line.product_id.is_uniforme:
                raise ValidationError("El artículo seleccionado no está marcado como 'Uniforme'.")
            if line.tipo_activo == 'epp' and not line.product_id.is_epp:
                raise ValidationError("El artículo seleccionado no está marcado como 'EPP'.")

    color = fields.Char(string='Color')
    observaciones = fields.Char(string='Observaciones')

    # Campo para obtener la talla dinámicamente de las variantes del producto
    talla = fields.Char(string='Talla', compute='_compute_talla', store=True)

    @api.depends('product_id', 'product_id.product_template_attribute_value_ids')
    def _compute_talla(self):
        for line in self:
            talla_val = ''
            if line.product_id:
                for attr_val in line.product_id.product_template_attribute_value_ids:
                    if 'talla' in attr_val.attribute_id.name.lower():
                        talla_val = attr_val.name
                        break
                if not talla_val and line.product_id.product_template_attribute_value_ids:
                    talla_val = ', '.join(line.product_id.product_template_attribute_value_ids.mapped('name'))
            line.talla = talla_val

    quantity = fields.Float(string='Cantidad Entregada', default=1.0, required=True)
    quantity_received = fields.Float(string='Cantidad Recibida', default=0.0)

    @api.constrains('quantity', 'quantity_received')
    def _check_quantities(self):
        for line in self:
            if line.quantity < 0 or line.quantity_received < 0:
                raise ValidationError("Las cantidades no pueden ser negativas.")
            if line.quantity_received > line.quantity:
                raise ValidationError("La cantidad recibida no puede ser mayor a la cantidad entregada.")

    fecha_entrega = fields.Date(
        string='Fecha de Entrega',
        default=fields.Date.context_today,
        required=True
    )

    fecha_reposicion = fields.Date(
        string='Fecha de Reposición'
    )

    state = fields.Selection([
        ('draft', 'Pendiente de Entrega'),
        ('delivered', 'Entregado'),
        ('returned', 'Devuelto')
    ], string='Estado', default='draft', tracking=True)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    # Campo añadido para mantener compatibilidad con las vistas existentes
    registration_number = fields.Char(string='Número de Registro')

    indumentaria_line_ids = fields.One2many(
        'hr.employee.indumentaria.line',
        'employee_id',
        string='Indumentaria Asignada'
    )

    def action_deliver_indumentaria(self):
        """Acción del botón: procesa la entrega y descarga los PDF según el tipo de activo."""
        self.ensure_one()

        # RESTRICCIÓN: Si el empleado está archivado (active = False), no permite la entrega
        if not self.active:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Acción no permitida',
                    'message': 'No se puede procesar la entrega de indumentaria a un empleado archivado.',
                    'type': 'danger',
                    'sticky': False,
                }
            }

        lines = self.indumentaria_line_ids
        if not lines:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Aviso',
                    'message': 'No hay artículos de indumentaria registrados para este empleado.',
                    'type': 'warning',
                    'sticky': False,
                }
            }

        # Actualiza a 'delivered' las líneas que estén pendientes
        for line in lines.filtered(lambda l: l.state == 'draft'):
            line.state = 'delivered'
            line.fecha_entrega = fields.Date.context_today(self)

        ctx = dict(
            self.env.context,
            uniforme_product_ids=lines.filtered(lambda l: l.tipo_activo == 'uniforme').mapped('product_id').ids,
            epp_product_ids=lines.filtered(lambda l: l.tipo_activo == 'epp').mapped('product_id').ids,
        )

        has_uniforme = any(l.tipo_activo == 'uniforme' for l in lines)
        has_epp = any(l.tipo_activo == 'epp' for l in lines)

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
            actions.append(report_uniforme.with_context(ctx).report_action(self))
        if report_epp:
            actions.append(report_epp.with_context(ctx).report_action(self))

        if not actions:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Éxito',
                    'message': 'Indumentaria entregada correctamente.',
                    'type': 'success',
                    'sticky': False,
                }
            }

        current_action = actions[-1]
        for prev_action in reversed(actions[:-1]):
            prev_action['next'] = current_action
            current_action = prev_action

        return current_action