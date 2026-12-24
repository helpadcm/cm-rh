from odoo import fields, models


class HrLlaveActivo(models.Model):
    _name = 'hr.llave.activo'
    _inherit = ['mail.thread']
    _description = 'Inventario de Llaves'
    _rec_name = 'name'
    _order = 'id desc'

    name = fields.Char(
        string='Nombre de llave',
        required=True,
        tracking=True,
    )
    station = fields.Char(
        string='Estación',
        tracking=True,
    )
    quantity = fields.Integer(
        string='Cantidad',
        default=1,
        required=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ('available', 'Disponible'),
            ('assigned', 'Asignado'),
        ],
        string='Estado',
        default='available',
        required=True,
        tracking=True,
    )
    history_ids = fields.One2many(
        comodel_name='hr.llave.activo.history',
        inverse_name='llave_id',
        string='Historial',
    )
    history_count = fields.Integer(
        string='Historial de entregas',
        compute='_compute_history_count',
    )
    reception_history_count = fields.Integer(
        string='Historial de recepciones',
        compute='_compute_reception_history_count',
    )

    def _compute_history_count(self):
        History = self.env['hr.llave.activo.history'].sudo()
        total = History.search_count([])
        for rec in self:
            rec.history_count = total

    def _compute_reception_history_count(self):
        History = self.env['hr.llave.activo.history'].sudo()
        total_recepciones = History.search_count([('received_date', '!=', False)])
        for rec in self:
            rec.reception_history_count = total_recepciones

    def _get_history_views(self):
        list_view = self.env.ref(
            'hr_employee_cm.view_hr_llave_activo_history_list',
            raise_if_not_found=False,
        )
        form_view = self.env.ref(
            'hr_employee_cm.view_hr_llave_activo_history_form',
            raise_if_not_found=False,
        )
        views = []
        if list_view:
            views.append((list_view.id, 'list'))
        if form_view:
            views.append((form_view.id, 'form'))
        return views or False

    def action_ver_historial_llaves(self):
        return {
            'name': 'Historial de entregas de llaves',
            'type': 'ir.actions.act_window',
            'res_model': 'hr.llave.activo.history',
            'view_mode': 'list,form',
            'views': self._get_history_views(),
            'domain': [],
            'target': 'current',
        }

    def action_ver_historial_recepciones_llaves(self):
        return {
            'name': 'Historial de recepciones de llaves',
            'type': 'ir.actions.act_window',
            'res_model': 'hr.llave.activo.history',
            'view_mode': 'list,form',
            'views': self._get_history_views(),
            'domain': [('received_date', '!=', False)],
            'target': 'current',
        }


class HrLlaveActivoHistory(models.Model):
    _name = 'hr.llave.activo.history'
    _description = 'Historial de Llave'
    _rec_name = 'employee_id'
    _order = 'id desc'

    llave_id = fields.Many2one(
        comodel_name='hr.llave.activo',
        string='Llave',
        ondelete='cascade',
        required=True,
    )
    station = fields.Char(
        string='Estación',
        related='llave_id.station',
        readonly=True,
    )
    quantity = fields.Integer(
        string='Cantidad',
        default=1,
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        string='Estado',
        related='llave_id.state',
        readonly=True,
    )
    employee_id = fields.Many2one(
        comodel_name='hr.employee',
        string='Empleado',
        readonly=True,
    )
    delivery_date = fields.Date(
        string='Entrega',
        readonly=True,
    )
    received_date = fields.Date(
        string='Recibió',
    )
    received_by_id = fields.Many2one(
        comodel_name='res.users',
        string='Recibido por',
    )