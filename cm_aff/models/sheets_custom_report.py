# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class AffCostSheetsCustomReport(models.TransientModel):
    _name = 'aff.cost.sheets.custom.report'
    _description = 'Reporte Personalizado de Hojas de Costo'

    @api.model
    def _format_usd(self, val):
        usd = self.env.ref('base.USD', raise_if_not_found=False) or self.env['res.currency'].search(
            [('name', '=', 'USD')], limit=1
        )
        amount = val or 0.0
        if usd:
            return usd.format(amount)
        return f"${amount:,.2f}"

    @api.model
    def get_report_data(self, filters=None):
        filters = filters or {}
        domain = []

        date_field = 'initial_date'

        # Si initial_date es fields.Date, usa filters['date_from'] sin hora.
        # Si es fields.Datetime, descomenta las líneas con hora.
        if filters.get('date_from'):
            domain.append((date_field, '>=', filters['date_from']))
            # domain.append((date_field, '>=', f"{filters['date_from']} 00:00:00"))

        if filters.get('date_to'):
            domain.append((date_field, '<=', filters['date_to']))
            # domain.append((date_field, '<=', f"{filters['date_to']} 23:59:59"))

        if filters.get('sheet_id'):
            domain.append(('id', '=', int(filters['sheet_id'])))

        search_term = (filters.get('search') or '').strip()
        if search_term:
            domain.append('|')
            domain.append(('name', 'ilike', search_term))
            domain.append(('line_ids.aircraft_id.msn', 'ilike', search_term))

        sheets = self.env['aff.cost.sheets'].search(domain, order='id desc')
        rows = []

        grand_est = 0.0
        grand_made = 0.0

        for sheet in sheets:
            aircraft_nodes = []
            sheet_est = 0.0
            sheet_made = 0.0
            sheet_matches_search = bool(
                search_term and search_term.lower() in (sheet.name or '').lower()
            )

            for line in sheet.line_ids:
                if filters.get('aircraft_id') and line.aircraft_id.id != int(filters['aircraft_id']):
                    continue

                aircraft_name = line.aircraft_id.msn if line.aircraft_id else _('Sin Aeronave')

                # Si hay búsqueda y la hoja no coincidió por nombre, filtra por MSN de aeronave
                if search_term and not sheet_matches_search:
                    if search_term.lower() not in aircraft_name.lower():
                        continue

                cost_lines = []

                # Costos Fijos
                for fixed in line.fixed_cost_ids:
                    cost_name = fixed.cost_id.name if getattr(fixed, 'cost_id', False) else _('Costo Fijo')
                    est = getattr(fixed, 'estimated_amount', 0.0) or 0.0
                    made = getattr(fixed, 'amount_made', 0.0) or 0.0
                    cost_lines.append({
                        'key': f"fixed_{line.id}_{fixed.id}",
                        'cost_type': 'fixed',
                        'name': _("[Fijo] %s") % cost_name,
                        'res_model': fixed._name,
                        'res_id': fixed.id,
                        'estimated_raw': est,
                        'made_raw': made,
                        'diff_raw': est - made,
                        'estimated_fmt': self._format_usd(est),
                        'made_fmt': self._format_usd(made),
                        'diff_fmt': self._format_usd(est - made),
                    })

                # Costos Variables
                for variable in line.variable_cost_ids:
                    cost_name = variable.cost_id.name if getattr(variable, 'cost_id', False) else _('Costo Variable')
                    est = getattr(variable, 'estimated_amount', 0.0) or 0.0
                    made = getattr(variable, 'amount_made', 0.0) or 0.0
                    cost_lines.append({
                        'key': f"var_{line.id}_{variable.id}",
                        'cost_type': 'variable',
                        'name': _("[Variable] %s") % cost_name,
                        'res_model': variable._name,
                        'res_id': variable.id,
                        'estimated_raw': est,
                        'made_raw': made,
                        'diff_raw': est - made,
                        'estimated_fmt': self._format_usd(est),
                        'made_fmt': self._format_usd(made),
                        'diff_fmt': self._format_usd(est - made),
                    })

                if filters.get('cost_type') in ('fixed', 'variable'):
                    cost_lines = [c for c in cost_lines if c['cost_type'] == filters['cost_type']]

                # Totales dinámicos de la aeronave según las líneas filtradas
                ac_est = sum(c['estimated_raw'] for c in cost_lines)
                ac_made = sum(c['made_raw'] for c in cost_lines)
                ac_diff = ac_est - ac_made

                sheet_est += ac_est
                sheet_made += ac_made

                aircraft_nodes.append({
                    'key': f"sheet_{sheet.id}_line_{line.id}",
                    'name': _("Aeronave: %s") % aircraft_name,
                    'estimated_raw': ac_est,
                    'made_raw': ac_made,
                    'diff_raw': ac_diff,
                    'estimated_fmt': self._format_usd(ac_est),
                    'made_fmt': self._format_usd(ac_made),
                    'diff_fmt': self._format_usd(ac_diff),
                    'children': cost_lines,
                })

            sheet_diff = sheet_est - sheet_made
            grand_est += sheet_est
            grand_made += sheet_made

            rows.append({
                'key': f"sheet_{sheet.id}",
                'sheet_id': sheet.id,
                'name': sheet.name or _('Hoja de Costos'),
                'estimated_raw': sheet_est,
                'made_raw': sheet_made,
                'diff_raw': sheet_diff,
                'estimated_fmt': self._format_usd(sheet_est),
                'made_fmt': self._format_usd(sheet_made),
                'diff_fmt': self._format_usd(sheet_diff),
                'aircrafts': aircraft_nodes,
            })

        grand_diff = grand_est - grand_made

        return {
            'rows': rows,
            'totals': {
                'estimated_fmt': self._format_usd(grand_est),
                'made_fmt': self._format_usd(grand_made),
                'diff_fmt': self._format_usd(grand_diff),
            },
        }

    @api.model
    def get_open_record_action(self, res_model, res_id):
        if not res_model or not res_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ver registro'),
            'res_model': res_model,
            'res_id': int(res_id),
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }