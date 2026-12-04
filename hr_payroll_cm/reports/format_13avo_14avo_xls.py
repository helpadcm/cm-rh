import base64
import io
from collections import OrderedDict, defaultdict
import xlsxwriter
from odoo import models, fields
from odoo.tools import float_round
from odoo.exceptions import ValidationError


MONTH_ABBR_ES = {
    1: 'ene', 2: 'feb', 3: 'mar', 4: 'abr', 5: 'may', 6: 'jun',
    7: 'jul', 8: 'ago', 9: 'sep', 10: 'oct', 11: 'nov', 12: 'dic',
}

# Ajusta estos códigos según las reglas de anticipo configuradas en tu nómina
ANTICIPO_RULE_CODES = {
    'ANT_AGU', 'ANT_14', 'ANTICIPO', 'ANTICIPO_AGUINALDO', 'ANTICIPO_14', 'ADV', 'ANTC1314'
}


def _iter_year_months(start_dt, end_dt):
    """Genera tuplas (year, month, 'mmm-YY') cronológicamente entre start_dt y end_dt."""
    if not start_dt and not end_dt:
        today = fields.Date.today()
        start_dt = end_dt = today
    elif start_dt and not end_dt:
        end_dt = start_dt
    elif end_dt and not start_dt:
        start_dt = end_dt

    if start_dt > end_dt:
        start_dt, end_dt = end_dt, start_dt

    yr = start_dt.year
    mo = start_dt.month
    result = []
    while (yr, mo) <= (end_dt.year, end_dt.month):
        label = f"{MONTH_ABBR_ES[mo]}-{str(yr)[-2:]}"
        result.append((yr, mo, label))
        if mo == 12:
            yr += 1
            mo = 1
        else:
            mo += 1
    return result


class format13avo14avoFormatXlsx(models.AbstractModel):
    _name = 'report.hr_payroll_cm.report_13avo_14avo_cm_xlsx'
    _inherit = 'report.report_xlsx.abstract'
    _description = "Formato 13avo y 14avo XLS"

    def generate_xlsx_report(self, workbook, data, docids):
        data = data or {}
        info = self.get_data(docids.ids if hasattr(docids, 'ids') else docids, data=data)
        sheet_title = f"Aguinaldo {info['title_year']}"
        sheet = workbook.add_worksheet(sheet_title[:31])

        company = self.env.user.company_id
        precision = company.currency_id.decimal_places or 2
        months_labels = info['months_labels']

        title_fmt = workbook.add_format({
            'bold': True, 'font_size': 13, 'align': 'center', 'valign': 'vcenter'
        })
        subtitle_fmt = workbook.add_format({
            'bold': True, 'font_size': 10, 'align': 'center', 'valign': 'vcenter'
        })
        header_fmt = workbook.add_format({
            'bold': True, 'font_size': 9, 'align': 'center', 'valign': 'vcenter',
            'bg_color': '#548235', 'font_color': '#FFFFFF', 'border': 1, 'text_wrap': True
        })
        emp_no_fmt = workbook.add_format({
            'font_size': 9, 'align': 'center', 'valign': 'vcenter',
            'border': 1, 'font_color': '#FF0000'
        })
        emp_name_fmt = workbook.add_format({
            'font_size': 9, 'align': 'left', 'valign': 'vcenter', 'border': 1
        })
        sal_mensual_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#C6E0B4'
        })
        month_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00'
        })
        month_change_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#D9D9D9'
        })
        devengado_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#C6E0B4', 'bold': True
        })
        aguinaldo_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#E2EFDA', 'bold': True
        })
        anticipo_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#FFFF00', 'bold': True
        })
        total_fmt = workbook.add_format({
            'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'border': 1, 'num_format': '#,##0.00', 'bg_color': '#C6E0B4', 'bold': True
        })
        subtotal_label_fmt = workbook.add_format({
            'bold': True, 'font_size': 9, 'align': 'left', 'valign': 'vcenter',
            'bg_color': '#92D050', 'border': 1
        })
        subtotal_num_fmt = workbook.add_format({
            'bold': True, 'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'bg_color': '#92D050', 'border': 1, 'num_format': '#,##0.00'
        })
        subtotal_zero_fmt = workbook.add_format({
            'bold': True, 'font_size': 9, 'align': 'right', 'valign': 'vcenter',
            'bg_color': '#92D050', 'border': 1, 'num_format': '0.00'
        })
        grand_label_fmt = workbook.add_format({
            'bold': True, 'font_size': 10, 'align': 'left', 'valign': 'vcenter',
            'bg_color': '#548235', 'font_color': '#FFFFFF', 'border': 1
        })
        grand_num_fmt = workbook.add_format({
            'bold': True, 'font_size': 10, 'align': 'right', 'valign': 'vcenter',
            'bg_color': '#548235', 'font_color': '#FFFFFF', 'border': 1, 'num_format': '#,##0.00'
        })

        last_col = 2 + len(months_labels) + 4
        sheet.merge_range(0, 2, 0, last_col, f"AGUINALDO {info['title_year']}", title_fmt)
        if info.get('date_range_label'):
            sheet.merge_range(1, 2, 1, last_col, info['date_range_label'], subtitle_fmt)

        headers = (
            ['No', 'NOMBRE DEL EMPLEADO', 'SALARIO MENSUAL']
            + [label for _, _, label in months_labels]
            + ['Devengado', 'Decimo Tercer mes de salario', 'Anticipo', 'Total 14 avo']
        )
        header_row = 3
        sheet.set_row(header_row, 26)
        for col, h_text in enumerate(headers):
            sheet.write(header_row, col, h_text, header_fmt)

        sheet.set_column(0, 0, 5)
        sheet.set_column(1, 1, 36)
        sheet.set_column(2, 2, 16)
        first_month_col = 3
        last_month_col = first_month_col + len(months_labels) - 1
        devengado_col = last_month_col + 1
        aguinaldo_col = devengado_col + 1
        anticipo_col = aguinaldo_col + 1
        total_col = anticipo_col + 1
        sheet.set_column(first_month_col, total_col, 13)

        c_first_m = xlsxwriter.utility.xl_col_to_name(first_month_col)
        c_last_m = xlsxwriter.utility.xl_col_to_name(last_month_col)
        c_dev = xlsxwriter.utility.xl_col_to_name(devengado_col)
        c_ag = xlsxwriter.utility.xl_col_to_name(aguinaldo_col)
        c_ant = xlsxwriter.utility.xl_col_to_name(anticipo_col)

        row = header_row + 1
        emp_count = 1
        subtotal_rows = []

        for department_name, department_info in info.get('department_data', {}).items():
            group_start_row = row

            for emp in department_info.get('employees', []):
                excel_row = row + 1
                monthly_vals = emp.get('monthly', {})

                sheet.write(row, 0, emp_count, emp_no_fmt)
                sheet.write(row, 1, emp.get('employee') or '', emp_name_fmt)
                sheet.write_number(
                    row, 2,
                    float_round(emp.get('monthly_salary', 0.0), precision_digits=precision),
                    sal_mensual_fmt
                )

                prev_val = None
                for idx, (yr, mo, _) in enumerate(months_labels):
                    col = first_month_col + idx
                    val = float_round(monthly_vals.get((yr, mo), 0.0), precision_digits=precision)
                    if val > 0:
                        fmt_to_use = (
                            month_change_fmt
                            if (prev_val is not None and prev_val > 0 and val != prev_val)
                            else month_fmt
                        )
                        sheet.write_number(row, col, val, fmt_to_use)
                        prev_val = val
                    else:
                        sheet.write(row, col, '', month_fmt)

                sheet.write_formula(
                    row, devengado_col,
                    f"=SUM({c_first_m}{excel_row}:{c_last_m}{excel_row})",
                    devengado_fmt
                )
                sheet.write_formula(
                    row, aguinaldo_col,
                    f"={c_dev}{excel_row}/12",
                    aguinaldo_fmt
                )

                ant_val = float_round(emp.get('anticipo', 0.0), precision_digits=precision)
                if ant_val > 0:
                    sheet.write_number(row, anticipo_col, ant_val, anticipo_fmt)
                else:
                    sheet.write(row, anticipo_col, '', month_fmt)

                sheet.write_formula(
                    row, total_col,
                    f"={c_ag}{excel_row}-{c_ant}{excel_row}",
                    total_fmt
                )

                row += 1
                emp_count += 1

            group_end_row = row
            sheet.write(row, 0, '', subtotal_label_fmt)
            sheet.write(row, 1, department_name, subtotal_label_fmt)

            for col in range(2, total_col + 1):
                col_let = xlsxwriter.utility.xl_col_to_name(col)
                if group_end_row >= group_start_row + 1:
                    formula = f"=SUM({col_let}{group_start_row + 1}:{col_let}{group_end_row})"
                else:
                    formula = "=0"

                is_month_col = (first_month_col <= col <= last_month_col)
                has_any_month_val = False
                if is_month_col and group_end_row >= group_start_row + 1:
                    m_idx = col - first_month_col
                    yr, mo, _ = months_labels[m_idx]
                    has_any_month_val = any(
                        float_round(e.get('monthly', {}).get((yr, mo), 0.0), precision_digits=precision) > 0
                        for e in department_info.get('employees', [])
                    )
                fmt_sub = subtotal_zero_fmt if (is_month_col and not has_any_month_val) else subtotal_num_fmt
                sheet.write_formula(row, col, formula, fmt_sub)

            subtotal_rows.append(row + 1)
            row += 1

        row += 1
        sheet.write(row, 0, '', grand_label_fmt)
        sheet.write(row, 1, 'GRAN TOTAL GENERAL', grand_label_fmt)
        for col in range(2, total_col + 1):
            col_let = xlsxwriter.utility.xl_col_to_name(col)
            if subtotal_rows:
                refs = ",".join(f"{col_let}{r}" for r in subtotal_rows)
                sheet.write_formula(row, col, f"=SUM({refs})", grand_num_fmt)
            else:
                sheet.write_number(row, col, 0.0, grand_num_fmt)

    def _get_slip_anticipo_amount(self, payslip):
        """Obtiene únicamente deducciones que correspondan a anticipos."""
        anticipo_amount = 0.0
        for line in payslip.line_ids:
            if line.total == 0:
                continue
            code = (line.salary_rule_id.code or '').upper()
            name = (line.salary_rule_id.name or '').lower()
            is_anticipo_rule = code in ANTICIPO_RULE_CODES or 'anticipo' in name
            if is_anticipo_rule and (line.category_id.code == 'DED' or line.total < 0 or code in ANTICIPO_RULE_CODES):
                anticipo_amount = float_round(anticipo_amount + abs(line.total), precision_digits=2)
        return anticipo_amount

    def get_data(self, docids, data=None):
        data = data or {}

        # 1. Obtener fechas desde el wizard (data) o desde el registro si se llamó directo
        start_dt = fields.Date.to_date(data.get('start_date')) if data.get('start_date') else False
        end_dt = fields.Date.to_date(data.get('end_date')) if data.get('end_date') else False

        if not start_dt or not end_dt:
            raise ValidationError('Debe indicar la fecha inicial y la fecha final en el wizard.')

        if start_dt > end_dt:
            raise ValidationError('La fecha inicial no puede ser mayor que la fecha final.')

        # 2. Buscar planillas dentro del rango de fechas
        domain = [
            ('date_from', '<=', end_dt),
            ('date_to', '>=', start_dt),
            ('type_lot', '=', 'normal'),
            ('employee_id.active', '=', True),
            ('state', 'in', ['validated', 'paid']),
        ]
        if data.get('payslip_run_id'):
            domain.append(('payslip_run_id', '=', data['payslip_run_id']))
        if data.get('department_ids'):
            domain.append(('employee_id.department_id', 'in', data['department_ids']))

        payslips = self.env['hr.payslip'].search(domain)
        if not payslips:
            raise ValidationError('No se encontraron planillas en el rango de fechas seleccionado.')

        months_labels = _iter_year_months(start_dt, end_dt)
        title_year = end_dt.year

        departments_dict = {}
        emp_agg = defaultdict(lambda: {
            'monthly_items': defaultdict(list),
            'monthly': defaultdict(float),
            'anticipo': 0.0,
            'monthly_salary': 0.0,
            'contract_init_date': None,
            'level': 0,
            'employee': '',
            'dept_name': '',
            'dept_level': 0,
        })

        for payslip in payslips:
            emp = payslip.employee_id
            dept_name = (emp.department_id.name or 'SIN DEPARTAMENTO').upper()
            slip_date = payslip.date_to or payslip.date_from or start_dt
            ym_key = (slip_date.year, slip_date.month)

            # Salario mensual de referencia (historial o salario base * 2)
            wage_amount = (emp.wage or 0.0) * 2
            if emp.historical_salaries_ids:
                lines = emp.historical_salaries_ids.sorted(
                    key=lambda l: l.end_date_payroll or fields.Date.max
                )
                for h_line in lines:
                    if h_line.end_date_payroll and slip_date <= h_line.end_date_payroll:
                        wage_amount = h_line.amount
                        break

            # Sumatoria del sueldo básico de la planilla en su mes
            basic_amount = self._get_slip_basic_amount(payslip)

            # Deducción únicamente si es anticipo
            anticipo_slip = self._get_slip_anticipo_amount(payslip)

            try:
                level_val = int(emp.level_number)
            except (TypeError, ValueError):
                level_val = 0

            entry = emp_agg[emp.id]
            entry['employee'] = emp.name or ''
            entry['employee_id'] = emp
            entry['dept_name'] = dept_name
            entry['dept_level'] = emp.department_id.priority_level or 0
            entry['level'] = level_val
            entry['contract_init_date'] = emp.contract_date_start
            entry['monthly_salary'] = float_round(wage_amount, precision_digits=2)

            self._add_or_sum_item(
                entry['monthly_items'][ym_key],
                {'rule_name': 'Sueldo Básico', 'amount': basic_amount, 'code': 'BASIC'},
            )
            entry['monthly'][ym_key] = float_round(
                sum(float_round(x['amount'], precision_digits=2) for x in entry['monthly_items'][ym_key]),
                precision_digits=2,
            )
            entry['anticipo'] = float_round(entry['anticipo'] + anticipo_slip, precision_digits=2)

        last_yr, last_mo, _ = months_labels[-1]
        last_ym_key = (last_yr, last_mo)

        for emp_vals in emp_agg.values():
            emp_vals['monthly'][last_ym_key] = float_round(
                emp_vals.get('employee_id').wage * 2,
                precision_digits=2,
            )

        for emp_vals in emp_agg.values():
            d_name = emp_vals['dept_name']
            if d_name not in departments_dict:
                departments_dict[d_name] = {
                    'employees': [],
                    'level': emp_vals['dept_level'],
                }
            departments_dict[d_name]['employees'].append(emp_vals)

        for department in departments_dict.values():
            department['employees'].sort(
                key=lambda e: (
                    e['level'] or 0,
                    e['contract_init_date'] or fields.Date.today()
                )
            )

        departments_dict = OrderedDict(
            sorted(
                departments_dict.items(),
                key=lambda item: item[1]['level'] or 0
            )
        )

        return {
            'department_data': departments_dict,
            'months_labels': months_labels,
            'title_year': title_year,
            'date_range_label': f"Del {start_dt.strftime('%d/%m/%Y')} al {end_dt.strftime('%d/%m/%Y')}",
        }

    def _add_or_sum_item(self, target_list, item, match_by='code'):
        if isinstance(item, (list, tuple)):
            for sub_item in item:
                self._add_or_sum_item(target_list, sub_item, match_by=match_by)
            return

        if not isinstance(item, dict):
            return

        key = item.get(match_by)
        for existing in target_list:
            if isinstance(existing, dict) and existing.get(match_by) == key:
                existing['amount'] = float_round(
                    (existing.get('amount') or 0.0) + (item.get('amount') or 0.0),
                    precision_digits=2,
                )
                return
        target_list.append(item)

    def _get_slip_basic_amount(self, payslip):
        """Calcula el salario básico de la nómina restando conceptos worked_days distintos de WORK100."""
        extras = 0.0
        other = 0
        if payslip.worked_days_line_ids:
            extras = sum(
                payslip.worked_days_line_ids.filtered(
                    lambda line: line.work_entry_type_id.code != 'WORK100'
                ).mapped('amount')
            )

        basic_amount = 0.0
        basic_salary_line_ids = payslip.line_ids.filtered(
            lambda line: line.salary_rule_id.code == 'BASIC'
        )
        if basic_salary_line_ids:
            basic_amount = sum(basic_salary_line_ids.mapped('total'))

        if payslip.input_line_ids:
            for l in payslip.input_line_ids:
                if l.name == "Retroactivo de salario ":
                    other += l.amount

        total_basic = basic_amount - extras + other
        return float_round(total_basic, precision_digits=2)