from odoo import api, fields, models

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_talento_humano = fields.Boolean(string='Para TH', default=False)
    is_uniforme = fields.Boolean(string='Uniforme', default=False)
    is_epp = fields.Boolean(string='EPP', default=False)

    @api.onchange('is_epp')
    def _onchange_is_epp(self):
        if self.is_epp and self.is_uniforme:
            self.is_uniforme = False

    @api.onchange('is_uniforme')
    def _onchange_is_uniforme(self):
            if self.is_uniforme and self.is_epp:
                self.is_epp = False


