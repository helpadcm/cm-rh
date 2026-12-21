from odoo import models, fields
import base64
import io
from odoo.tools import float_round

class employeePayslipXlsx(models.AbstractModel):
    _name = 'report.hr_payroll_cm.employee_payslip_xlsx'
    _inherit = 'report.report_xlsx.abstract'
    _description = "Resumen de nominas de empleado"

    def generate_xlsx_report(self, workbook, data, docids):
        info = self.get_data(data.get('start_date'),data.get('end_date'),data.get('employee_id'))
        sheet = workbook.add_worksheet('Planilla')

        # Obtener la empresa y el logo
        company = self.env.user.company_id
        if company.logo:
            image_data = io.BytesIO(base64.b64decode(company.logo))  # Decodificar logo
            sheet.insert_image('A1', 'logo.png', {'image_data': image_data, 'x_scale': 0.2, 'y_scale': 0.15})  # Ajustar tamaño


        # Formatos
        format1 = workbook.add_format({'font_size': 14, 'bottom': True, 'right': True, 'left': True, 'top': True, 'align': 'vcenter', 'bold': True})
        header_format = workbook.add_format({'font_size': 10, 'bold': True, 'align': 'center', 'bg_color': '#58D68D', 'color': '#000000', 'border': 2, 'text_wrap':True})
        dept_format = workbook.add_format({'font_size': 12, 'bold': True, 'align': 'center', 'bg_color': '#58D68D', 'right': True, 'left': True})
        dept_name_format = workbook.add_format({'font_size': 12, 'bold': True, 'align': 'center', 'bg_color': '#58D68D', 'border': 1})
        money_format = workbook.add_format({'font_size': 10, 'num_format': '#,##0.00','text_wrap':True,'right': True, 'left': True})
        totals_format = workbook.add_format({'font_size': 10, 'border': 1, 'bold': True, 'num_format': '#,##0.00', 'bg_color': '#58D68D'})
        count_format = workbook.add_format({'font_size': 10, 'align': 'left', 'bold': True, 'right': True, 'left': True, 'color': '#FF0000'})
        total_totals_format = workbook.add_format({'font_size': 10, 'border': 1, 'bold': True, 'num_format': '#,##0.00', 'bg_color': '#58D68D'})

        count_format.set_align('center')
        header_format.set_align('center')
        header_format.set_align('vcenter')
        format1.set_align('center')

        company_name = company.name
        sheet.merge_range('D2:M2', company_name, format1)
        sheet.merge_range('D3:M3', info.get('payslip_name'), format1)

        # Columnas base
        headers = [
            'No.', 'Fecha de nomina', 'ID', 'No. de cuenta', 'Empleado', 'Puesto',
            'Salario Mensual', 'Salario Quincenal'
        ]

        # Agregar reglas salariales dinámicamente
        headers += info.get('incomes_name', []) + ['Total Devengado']
        headers += info.get('deductions_name', []) + ['Total Deducciones', 'TOTAL NETO A PAGAR']

        # Escribir encabezados
        for col, header in enumerate(headers):
            sheet.write(6, col, header, header_format)
            if col == 0:
                sheet.set_column(col, col, 5)
            else:
                sheet.set_column(col, col, 15)


        row = 7
        emp_count = 1
        grand_totals = {name: 0 for name in headers[8:]}  # Acumulador para gran total
        # Iterar sobre departamentos y empleados agrupados
        for department_name, department_info in info.get('department_data').items():
            dept_totals = {name: 0 for name in headers[8:]}  # Acumulador para cada departamento

            for employee in department_info.get('employees'):
                total_incomes = 0
                for inc in employee.get('incomes'):
                    if inc.get('rule_name') != 'Horas':
                        total_incomes += inc.get('amount')
                    

                salario_quincenal = employee.get('salary')
                total_ingresos = total_incomes
                total_devengado = salario_quincenal + total_ingresos  # **CORREGIDO**
                total_deducciones = abs(sum(x['amount'] for x in employee.get('deductions')))
                total_neto = total_devengado - total_deducciones

                # Acumular valores al total del departamento
                dept_totals['Total Devengado'] += total_devengado
                dept_totals['Total Deducciones'] += total_deducciones
                dept_totals['TOTAL NETO A PAGAR'] += total_neto

                for rule in info.get('incomes_name'):
                    amount = next((x['amount'] for x in employee.get('incomes') if x['rule_name'] == rule), 0)
                    dept_totals[rule] += amount

                for rule in info.get('deductions_name'):
                    amount = next((x['amount'] for x in employee.get('deductions') if x['rule_name'] == rule), 0)
                    dept_totals[rule] += amount

                # Escribir datos del empleado
                sheet.write(row, 0, emp_count, count_format)
                sheet.write(row, 1, employee.get('entry_date'), money_format)
                sheet.write(row, 2, employee.get('identity'), money_format)
                sheet.write(row, 3, employee.get('bank_account') or '', money_format)
                sheet.write(row, 4, employee.get('employee'), money_format)
                sheet.write(row, 5, employee.get('job') or '', money_format)
                sheet.write_number(row, 6, employee.get('monthly_salary'), money_format)
                sheet.write_number(row, 7, salario_quincenal, money_format)

                col = 8
                for rule in info.get('incomes_name'):
                    amount = next((x['amount'] for x in employee.get('incomes') if x['rule_name'] == rule), 0)
                    if amount == 0:
                        sheet.write(row, col, '', money_format)
                    else:
                        sheet.write_number(row, col, amount, money_format)
                    col += 1

                sheet.write_number(row, col, total_devengado, total_totals_format)  # **CORREGIDO**
                col += 1

                for rule in info.get('deductions_name'):
                    amount = abs(next((x['amount'] for x in employee.get('deductions') if x['rule_name'] == rule), 0))
                    if amount == 0:
                        sheet.write(row, col, '', money_format)
                    else:
                        sheet.write_number(row, col, amount, money_format)
                    col += 1
                sheet.write_number(row, col, total_deducciones, total_totals_format)
                col += 1

                sheet.write_number(row, col, total_neto, money_format)

                row += 1
                emp_count += 1

            # Escribir totales del departamento
            sheet.merge_range('A%s:H%s'%(row+1,row+1), department_name, dept_name_format)
            # sheet.write(row, 0, department_name, dept_format)
            col = 8
            for key in headers[8:]:
                sheet.write_number(row, col, abs(dept_totals[key]), totals_format)
                grand_totals[key] += dept_totals[key]  # Acumulamos en el gran total general
                col += 1
            row += 1

        # Gran total general en la última fila
        row+=3
        sheet.merge_range('A%s:H%s'%(row+1,row+1), 'GRAN TOTAL GENERAL', dept_name_format)
        col = 8
        for key in headers[8:]:
            sheet.write_number(row, col, grand_totals[key], total_totals_format)
            col += 1
            

    def get_data(self, start_date, end_date, employee):
        departments_dict = {}
        deductions_name = []
        incomes_name = []
        fortnight_amount = 0
        other_incomes = 0

        payslips = self.env['hr.payslip'].search([('date_from', '>=', start_date),('date_to', '<=', end_date),('employee_id', '=', employee)])
        payslip_name = ''
        for payslip in payslips:
            department_name = payslip.employee_id.department_id.name
            deductions = []
            incomes = []
            payslip_name = 'Resumen de nominas %s'%(payslip.employee_id.name)

            fortnight_amount = payslip.employee_id.wage
            if payslip.worked_days_line_ids:
                line_id = payslip.worked_days_line_ids.filtered(lambda line: line.work_entry_type_id.code == 'WORK100')
                if line_id and line_id.amount > 0:
                    fortnight_amount = line_id.amount
                else:
                    if payslip.employee_id.historical_salaries_ids:
                        result = self.get_historical_salary(payslip.employee_id, payslip.date_to)
                        if result > 0:
                            fortnight_amount = result

                for entry in payslip.worked_days_line_ids:
                    if entry.work_entry_type_id.code != 'WORK100':
                        entry_amount = entry.amount
                        if entry_amount == 0:
                            entry_amount = self.get_entry_amount(entry.work_entry_type_id.code, (fortnight_amount*2), payslip, entry.number_of_hours)
                        
                        other_incomes += entry_amount
                        if entry.work_entry_type_id.name not in incomes_name:
                            incomes_name.append('Horas')
                            incomes_name.append(entry.work_entry_type_id.name)
                        incomes.append({'rule_name': 'Horas', 'amount': entry.number_of_hours})
                        incomes.append({'rule_name': entry.work_entry_type_id.name, 'amount': entry_amount})

            if not payslip.worked_days_line_ids:
                line_id = payslip.line_ids.filtered(lambda line: line.salary_rule_id.code == 'BASIC')
                if line_id:
                    fortnight_amount = line_id.total


            for line in payslip.line_ids:
                if line.category_id.code == 'ALW':
                    if line.salary_rule_id.name not in incomes_name:
                        incomes_name.append(line.salary_rule_id.name)
                    incomes.append({'rule_name': line.salary_rule_id.name, 'amount': line.total})

                if line.category_id.code == 'DED':
                    if line.salary_rule_id.name not in deductions_name:
                        deductions_name.append(line.salary_rule_id.name)
                    deductions.append({'rule_name': line.salary_rule_id.name, 'amount': line.total})

            employee_vals = {
                'entry_date': payslip.date_from.strftime('%d/%m/%Y'),
                'identity': payslip.employee_id.identification_id,
                'bank_account': payslip.employee_id.bank_account_ids.acc_number,
                'employee': payslip.employee_id.name,
                'job': payslip.employee_id.job_id.name,
                'monthly_salary': fortnight_amount * 2,
                'salary': fortnight_amount,
                'deductions': deductions,
                'incomes': incomes
            }

            if department_name not in departments_dict:
                departments_dict[department_name] = {'employees': []}
            departments_dict[department_name]['employees'].append(employee_vals)

        return {'department_data': departments_dict, 'deductions_name': deductions_name, 'incomes_name': incomes_name, 'payslip_name': payslip_name}

    def get_historical_salary(self, employee, date):
        fortnight_amount = 0.0
        if not employee or not date:
            return fortnight_amount

        target_date = fields.Date.to_date(date)

        if employee.historical_salaries_ids:
            lines = employee.historical_salaries_ids.sorted(
                key=lambda l: l.end_date_payroll or py_date.max
            )

            for line in lines:
                # Evalúa que la fecha de la planilla esté entre start_date y end_date_payroll
                if (
                    line.start_date
                    and line.end_date_payroll
                    and line.start_date <= target_date <= line.end_date_payroll
                ):
                    fortnight_amount = line.amount / 2.0
                    break
        return fortnight_amount

    def get_entry_amount(self, code, wage, payslip, hours):
        company = self.env.user.company_id
        precision = company.currency_id.decimal_places or 2
        rounding = company.currency_id.rounding
        amount_days = 0.0
        hours_amount = (wage / 30 / 8)
        if code == 'OVERTIME':
            hours_extra = hours_amount * 1.25
            raw_total = hours_extra * hours
            clean_total = round(raw_total, 6)
            amount_days = float_round(clean_total, precision_rounding=rounding)

        elif code == 'OVERTIME50':
            hours_extra = hours_amount * 1.50
            raw_total = hours_extra * hours
            clean_total = round(raw_total, 6)
            amount_days = float_round(clean_total, precision_rounding=rounding)

        elif code == 'OVERTIME75':
            hours_extra = hours_extra * 1.75
            raw_total = hours_extra * hours
            clean_total = round(raw_total, 6)
            amount_days = float_round(clean_total, precision_rounding=rounding)

        elif code == 'WORK100':
            date_from = payslip.date_from
            date_to = payslip.date_to

            contract_start = payslip.employee_id.contract_date_start
            contract_end = payslip.employee_id.contract_date_end

            # Por defecto, salario completo
            amount_days = payslip.employee_id.contract_wage
            if payslip.employee_id.historical_salaries_ids:
                salary_historical = self.get_historical_salary(payslip.employee_id,worked_days.payslip_id.date_to)
                if salary_historical > 0:
                    amount_days = salary_historical

            # Verificar si el inicio o final del contrato
            # están dentro del período de la nómina
            contract_affects_period = (
                (contract_start and date_from <= contract_start <= date_to)
                or
                (contract_end and date_from <= contract_end <= date_to)
            )

            if contract_affects_period:

                # Fecha desde la que se debe pagar
                payment_start = max(
                    date_from,
                    contract_start
                ) if contract_start else date_from

                # Fecha hasta la que se debe pagar
                payment_end = min(
                    date_to,
                    contract_end
                ) if contract_end else date_to
                
                #Si el dia final tiene 31 dias restar un dia
                if payment_end.day == 31:
                    payment_end = payment_end - timedelta(days=1)

                # Días trabajados, incluyendo ambos días
                days_worked = (payment_end - payment_start).days + 1

                # Salario diario usando 30 días
                daily_amount = (payslip.employee_id.contract_wage * 2) / 30

                # Salario proporcional
                amount_days = float_round((daily_amount * days_worked), precision_rounding=rounding)
        return amount_days