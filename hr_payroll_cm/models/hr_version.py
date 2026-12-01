from odoo import fields, models, api
from odoo.exceptions import ValidationError
from datetime import datetime, timedelta
from collections import defaultdict
from datetime import date as py_date
from odoo.tools import float_round
import pytz

class versionInh(models.Model):
    _inherit = 'hr.version'

    # monthly_wage = fields.Monetary(string="Salario Mensual", tracking=True)

    def calculate_deductions(self, code, payslip=False):
        amount = 0
        name = ''
        if code not in self.employee_id.skip_rules_ids.mapped('code'):
            if code in ['RAP','SSH']:
                amount, name = self.calculate_rap(code)
            else:
                deduction_ids = self.env['hr.other.deductions'].search([('employee_id','=',self.employee_id.id),('state','=','in_progress'),('input_type_id.code','=',code)])
                if deduction_ids:
                    name = ','.join([dedu.name for dedu in deduction_ids])
                    for ded in deduction_ids:
                        if ded.input_type_id.code == code:
                            # payslip.salary_attachment_ids = [(4, ded.id)]
                            if not ded.by_quotes:
                                amount += ded.amount
                                if not payslip:
                                    raise ValidationError(f"""Revise la configuracion de la regla salarial {code}""")
                                    
                                ded.payslip_id = payslip.id
                            else:
                                if not payslip:
                                    raise ValidationError(f"""Revise la configuracion de la regla salarial {code}""")

                                line_id = ded.payment_plan_ids.filtered(lambda plan: plan.date == payslip.date_from)
                                if line_id:
                                    amount += line_id.amount
                                    line_id.payslip_id = payslip.id
                                    line_id.state = 'paid'
        return amount, name

    def get_transport_bonus(self, payslip):
        domain = [('payslip_date_from','<=',payslip.date_from),('payslip_date_to','>=',payslip.date_to),('employee_id','=',self.employee_id.id),('state','=','finalized')]
        mark_ids = self.env['hr.employee.attendance.record'].search(domain)
        amount = 0
        if mark_ids:
            amount = sum(mark_ids.mapped('tb_pay'))
        return amount

    def calculate_basic(self,payslip):
        company = self.env.user.company_id
        precision = company.currency_id.decimal_places or 2
        rounding = company.currency_id.rounding
        if payslip.worked_days_line_ids:
            work100_amount = sum(payslip.worked_days_line_ids.filtered(lambda line: line.work_entry_type_id.code == 'WORK100').mapped('amount'))
            extras_amount = sum(payslip.worked_days_line_ids.filtered(lambda line: line.work_entry_type_id.code != 'WORK100').mapped('amount'))

            if work100_amount == 0:
                work100_amount = self.wage

            amount = work100_amount + extras_amount
        else:
            amount = self.get_wage(self.employee_id, payslip)
        return amount


    def calculate_dt_dc(self, payslip,double=True):
        payslip_ids =  self.env['hr.payslip'].search([('date_to','>=',payslip.date_from),('date_to','<=',payslip.date_to),('employee_id','=',payslip.employee_id.id),('type_lot','=','normal')])
        basic_amount = 0
        extras = 0
        other = 0
        for slip in payslip_ids:
            if slip.worked_days_line_ids:
                extras += sum(slip.worked_days_line_ids.filtered(lambda line: line.work_entry_type_id.code != 'WORK100').mapped('amount'))

            basic_salary_line_id = slip.line_ids.filtered(lambda line: line.salary_rule_id.code == 'BASIC')
            if basic_salary_line_id:
                basic_amount += basic_salary_line_id.total

            if slip.input_line_ids:
                for l in slip.input_line_ids:
                    if l.name == "Retroactivo Salario Minimo 2026":
                        other += l.amount

        if double:
            contract_actual = (self.wage * 2)
        else:
            contract_actual = self.wage
        total = contract_actual + basic_amount - extras + other
        return (total / 12)

    def calculate_rap(self, code, payslip):
        amount = 0
        name = ''
        if code not in self.employee_id.skip_rules_ids.mapped('code'):
            rap_id = self.env['hr.settings.rap'].search([])
            if len(rap_id) == 0:
                raise ValidationError("Debe crear las configuraciones de RAP antes")
            if code == 'RAP':
                percentage = (rap_id.percentage) / 100
                total_salary = self.wage * 2
                if self.employee_id.historical_salaries_ids:
                    result = self.get_historical_salary(self.employee_id, payslip.date_to) * 2
                    if result > 0:
                        total_salary = result

                name = 'RAP'
                amount = ((total_salary - rap_id.min_salary) * percentage) / 2
            elif code == 'SSH':
                amount = rap_id.ihss_amount / 2
                name = 'IHSS'

        return amount * -1, name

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

    def get_wage(self, employee, payslip):
        company = self.env.user.company_id
        precision = company.currency_id.decimal_places or 2
        rounding = company.currency_id.rounding

        date_from = payslip.date_from
        date_to = payslip.date_to

        contract_start = employee.contract_date_start
        contract_end = employee.contract_date_end

        # Por defecto, salario completo
        amount = self.wage
        if employee.historical_salaries_ids:
            salary_historical = self.get_historical_salary(employee, payslip.date_to)
            if salary_historical > 0:
                amount = salary_historical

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
            daily_amount = (self.wage * 2) / 30

            # Salario proporcional
            amount = float_round((daily_amount * days_worked), precision_rounding=rounding)
        return amount