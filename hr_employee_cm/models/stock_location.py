from odoo import fields, models


class StockLocation(models.Model):
    _inherit = 'stock.location'

    allowed_user_ids = fields.Many2many(
        comodel_name='res.users',
        relation='stock_location_allowed_user_rel',
        column1='location_id',
        column2='user_id',
        string='Usuarios permitidos',
        help='Si se especifican usuarios, solo ellos podrán seleccionar esta ubicación en las entregas de activos.',
    )