# -*- coding: utf-8 -*-
from odoo import api, models, fields, _
from datetime import datetime, timedelta
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools import float_is_zero, float_round, float_compare

states = [
    ('draft', 'Borrador'),
    ('required', 'Solicitado'),
    ('approved', 'Aprobado'),
    ('assigned', 'Pendiente de liquidar'),
    ('pending','Liquidacion Conforme'),
    ('exception','Liquidacion Excepcional'),
    ('legal','Legal'),
    ('finalized', 'Finalizado'),
    ('canceled', 'Cancelado')
]

class expensesRequest(models.Model):
    _name = 'cm.expenses.request'
    _description = "Solicitud de viaticos"
    _inherit = ['mail.thread','mail.activity.mixin']
    _order = "name desc"

    @api.model
    def default_get(self, fields):
        rec = super(expensesRequest, self).default_get(fields)
        user = self.env.user
        employee_id = self.env['hr.employee'].sudo().search([('user_id','=',user.id)])
        if employee_id:
            permitted_processes_ids = False
            default_process_id = False
            if employee_id.user_id:
                permitted_processes_ids = self.env['crossovered.activity'].search([('user_ids','in',employee_id.user_id.ids)])
                if len(permitted_processes_ids) == 1:
                    default_process_id = permitted_processes_ids.id

            account_number = ''
            edit = False
            if employee_id.sudo().bank_account_ids:
                account_number = employee_id.sudo().bank_account_ids[0].acc_number

            if self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
                edit = True

            if not employee_id.expense_approver_id:
                raise ValidationError("No se ha definido un aprobador de viáticos para el colaborador %s, por favor contacte a su administrador de odoo" % (employee_id.name))

            allow_employee_ids = self.env['hr.employee'].search([('expense_approver_id','=',employee_id.id)])
            if self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
                allow_employee_ids = self.env['hr.employee'].search([])

            rec.update({
                'department_id': employee_id.department_id.id,
                'job_id': employee_id.job_id.id,
                'employee_id': employee_id.id,
                'assign_to_id': employee_id.id,
                'process_ids': permitted_processes_ids,
                'process_id': default_process_id,
                'boss_id': employee_id.expense_approver_id.id,
                'account_number': account_number,
                'date': datetime.now().date(),
                'edit_employee': edit,
                'allow_employee_ids': allow_employee_ids
            })
        return rec

    name = fields.Char(string="Nombre",default="Borrador",tracking=True,copy=False)
    employee_id = fields.Many2one('hr.employee',string="Solicitado por",tracking=True)
    job_id = fields.Many2one('hr.job',string="Puesto",tracking=True)
    department_id = fields.Many2one('hr.department',string="Departamento",tracking=True)
    purpose = fields.Char(string="Proposito del gasto",tracking=True,copy=False)
    account_number = fields.Char(string="Numero de cuenta",tracking=True)
    account_number_usd = fields.Char(string="Numero de cuenta(USD)",tracking=True)
    date = fields.Date(string="Fecha de solicitud",tracking=True)
    observations = fields.Text(string="Observaciones",tracking=True,copy=False)
    state = fields.Selection(states,string="Estado",default="draft",tracking=True,copy=False)
    boss_id = fields.Many2one('hr.employee',string="Jefe Inmediato",copy=True)
    assign_to_id = fields.Many2one('hr.employee',string="Asignado a",copy=True,tracking=True)
    allow_employee_ids = fields.Many2many('hr.employee',string="Empleados a cargo",copy=True,tracking=True)

    advance_amount = fields.Float(string="Anticipo al Empleado", compute="calculate_totals")
    total_expense_amount = fields.Float(string="Total de gastos", compute="calculate_totals")
    balance_employee_amount = fields.Float(string="Saldo en Control del Empleado", compute="calculate_totals")
    infavor_employee_amount = fields.Float(string="Saldo a Favor del Empleado", compute="calculate_totals")
    refund_amount = fields.Float(string="Reembolso", copy=False)

    request_details_ids = fields.One2many('cm.expenses.request.details','request_id',string="Detalles de solicitud",copy=True)
    expenses_ids = fields.One2many('hr.expense','request_id',string="Lista de gastos")

    need_tickets = fields.Boolean(string="Necesita boletos",tracking=True)
    need_transport = fields.Boolean(string="Necesita transporte",tracking=True)
    need_hotel = fields.Boolean(string="Necesita hotel",tracking=True)
    hotel_specifications = fields.Text(string="Especificaciones de hotel",tracking=True)
    reason_expense = fields.Selection([('tour','Gira'),('training','Capacitación')],string="Motivo de gasto",tracking=True)
    process_id = fields.Many2one('crossovered.activity', string="Proceso",tracking=True)
    process_ids = fields.Many2many('crossovered.activity',string="Procesos permitidos")
    limit_date = fields.Date(string="Fecha limite de liquidacion",compute="_calculate_limit_date")
    notification_sent = fields.Boolean(string="Notificacion Enviada")
    omit_settlement = fields.Boolean(string="Omitir liquidacion")
    edit_employee = fields.Boolean(string="Editar Empleado")
    refund_state = fields.Selection([('na','No Aplica'),('without_refund','Sin Reembolsar'),('refunded','Reembolsado')],string="Estado de Reembolso",default="na",tracking=True)
    refund_done = fields.Boolean(string="Reembolso realizado",copy=False)

    exeption_id = fields.Many2one('expense.exceptional.reason',string='Motivo de Excepcion',copy=False,tracking=True)
    description = fields.Text(string="Motivo",copy=False,tracking=True)

    tickets_request_ids = fields.One2many('cm.expenses.request.ticket','expense_request_id',string="Solicitud de boletos")
    quote_amount_tickets = fields.Float(string="Cotizacion Boletos",compute="calculate_totals")
    ctis_hotels_ids = fields.Many2many('cargo.airport',string="Reservar hotel en:")

    request_type = fields.Selection([('national','Nacional'),('international','Internacional')], string="Tipo de solicitud", default="national")
    currency_id = fields.Many2one('res.currency',string="Moneda")
    direct_settlement = fields.Boolean(string="Liquidacion directa",default=False)

    lodging_details_ids = fields.One2many('cm.expenses.request.lodging','request_id',string="Detalles de hospedaje")


    @api.onchange("request_type")
    def request_type_change(self):
        base_USD = self.env.ref('base.USD')
        base_HNL = self.env.ref('base.HNL')
        if self.request_type == 'national':
            self.currency_id = base_HNL.id
        else:
            self.currency_id = base_USD.id

    def refunded_balance(self):
        if self.refund_state == 'without_refund':
            self.create_debit()
            self.refund_state = 'refunded'
            self.refund_done = True

    def create_debit(self):
        self.env.user.company_id = 1
        journal_id = self.env['account.journal'].search([('code','=','BPLPS')])
        account_id = self.env['account.account'].search([('code','=','105.01')])
        debit_id = self.env['debit.credit'].create({
            'journal_id': journal_id.id,
            'date':(datetime.now() - timedelta(hours=6)).date(),
            'doc_type': 'debit',
            'state': 'draft',
            'total': self.infavor_employee_amount,
            'name': f"Reembolso a empleado {self.assign_to_id.name} mediante solicitud {self.name}",
            'request_id': self.id
        })

        self.env['debit.credit.name'].create({
            'account_id': account_id.id,
            'name': f"Reembolso a empleado {self.assign_to_id.name} mediante solicitud {self.name}",
            'amount': self.infavor_employee_amount,
            'chqmanalitics': self.assign_to_id.analytic_account_id.id or False,
            'debit_credit_id': debit_id.id,
            'type': 'dr'
        })
        debit_id.with_context(state='draft', default_state='draft').action_validate()

    @api.onchange('infavor_employee_amount','refund_done','exeption_id')
    def _onchange_infavor_employee_amount(self):
        if not self.refund_done:
            if self.infavor_employee_amount > 0:
                if self.exeption_id.skip_exception:
                    self.refund_state = 'na'
                else:
                    self.refund_state = 'without_refund'
            else:
                self.refund_state = 'na'
        else:
            self.refund_state = 'refunded'

    @api.depends('request_details_ids')
    def _calculate_limit_date(self):
        for rec in self:
            rec.limit_date = False
            if rec.request_details_ids:
                last_line_id = rec.request_details_ids[-1]
                if last_line_id:
                    current_date = last_line_id.date
                    days_added = 0

                    while days_added < 5:
                        current_date += timedelta(days=1)

                        # Lunes=0 ... Viernes=4
                        if current_date.weekday() < 5:
                            days_added += 1
                    rec.limit_date = current_date

    @api.depends('request_details_ids','expenses_ids','refund_amount','tickets_request_ids')
    def calculate_totals(self):
        for rec in self:
            total_advance = 0
            total_expenses = 0
            total_tickets_amount = 0
            if rec.request_details_ids:
                total_advance = sum(rec.request_details_ids.mapped('total_amount'))

            if rec.tickets_request_ids:
                total_tickets_amount = sum(rec.tickets_request_ids.mapped('quote_amount'))
                total_advance += total_tickets_amount
            
            if rec.expenses_ids:
                total_expenses = sum(rec.expenses_ids.mapped('total_amount_currency'))

            rec.advance_amount = total_advance
            rec.total_expense_amount = total_expenses
            rec.quote_amount_tickets = total_tickets_amount

            control_employee_amount = total_advance - total_expenses
            if control_employee_amount <= 0:
                rec.balance_employee_amount = 0
            else:
                rec.balance_employee_amount = control_employee_amount - rec.refund_amount

            infavor_total = total_expenses - total_advance
            if infavor_total <= 0:
                rec.infavor_employee_amount = 0
            else:
                rec.infavor_employee_amount = infavor_total

    @api.onchange('assign_to_id')
    def get_assign_to_data(self):
        if self.assign_to_id:
            if not self.assign_to_id.expense_approver_id:
                raise ValidationError("No se ha definido un aprobador de viáticos para el colaborador %s, por favor contacte a su administrador de odoo" % (self.assign_to_id.name))

            # ASIGNACIÓN DIRECTA (Sin self.write):
            self.department_id = self.assign_to_id.department_id.id
            self.job_id = self.assign_to_id.job_id.id
            self.boss_id = self.assign_to_id.expense_approver_id.id
            
            # Validación segura de la cuenta bancaria:
            if self.assign_to_id.bank_account_ids:
                self.account_number = self.assign_to_id.bank_account_ids[0].acc_number
            else:
                self.account_number = False

    @api.onchange('employee_id')
    def get_employee_data(self):
        if not self.employee_id:
            # Limpiar asignando False para no corromper la memoria del cliente web
            self.process_ids = False
            self.process_id = False
            self.allow_employee_ids = False
            return

        if self.employee_id.user_id:
            permitted_processes_ids = self.env['crossovered.activity'].search([('user_ids', 'in', self.employee_id.user_id.ids)])
            allow_employee_ids = self.env['hr.employee'].search([('expense_approver_id', '=', self.employee_id.id)])
            
            if self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
                allow_employee_ids = self.env['hr.employee'].search([])

            # Asignación directa limpia:
            self.process_ids = permitted_processes_ids
            self.allow_employee_ids = allow_employee_ids

            if len(permitted_processes_ids) == 1:
                self.process_id = permitted_processes_ids.id
            else:
                self.process_id = False
                    
    def change_state(self):
        next_state = self.env.context.get('state')
        if self.name == 'Borrador':
            sequence_id = self.env.ref('cm_expenses_request.expenses_request_sequence')
            if sequence_id:
                self.name = sequence_id.next_by_id()
        
        if next_state == 'required':
            rec_ids = self.search([('state','=','assigned'),('assign_to_id','=',self.assign_to_id.id)])
            if len(rec_ids) >= 3:
                rec_names = ', '.join([rec.name for rec in rec_ids])
                raise ValidationError(f"No puede validar la solicitud, tiene tres liquidaciones pendientes: {rec_names}. Debe liquidar al menos una para poder solicitar una nueva,")

            currency_ids = self.request_details_ids.mapped('currency_id')
            if len(currency_ids) > 1:
                raise ValidationError(f"Solo se puede realizar solicitud en una sola moneda, en este caso {self.currency_id.currency_unit_label}")

            if len(self.request_details_ids) == 0:
                raise ValidationError("Debe agregar al menos una linea en los detalles de gastos")

            if self.need_hotel and not self.lodging_details_ids:
                raise ValidationError("Si necesita hotel debe agregar al menos un detalle de hospedaje para enviar la solicitud.")

            if self.need_tickets: 
                if len(self.tickets_request_ids) == 0:
                    raise ValidationError("Si necesita boletos, debe ingresar los datos para solicitud de boletos")

                for line in self.tickets_request_ids:
                    if not line.passport_file:
                        raise ValidationError("Debe agregar fotocopia de su identidad o pasaporte en su solicitud de boletos aereos.")
            
            if self.boss_id.id == self.employee_id.id:
                next_state = 'approved'
            else:
                self.send_email(next_state)

        if next_state in ['assigned','exception','approved']:
            if not self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
                if self.boss_id.user_id.id != self.env.user.id and next_state == 'approved':
                    raise ValidationError("Solo el aprobador de viaticos para este empleado puede aprobar en esta solicitud")

            if next_state == 'approved':
                if self.need_hotel:
                    self.send_email_hotel()
                if self.need_tickets:
                    self.create_ticket_request()

            self.send_email(next_state)


        if next_state == 'pending':
            with_exception = False
            if not self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
                if self.assign_to_id.user_id.id != self.env.user.id:
                    raise ValidationError("Solo el empleado asignado a la solicitud puede enviar a liquidar")

            has_employee_balance = float_compare(self.balance_employee_amount, 0.0, precision_digits=2) > 0

            if len(self.expenses_ids) == 0 and has_employee_balance:
                raise ValidationError("Debe agregar al menos un gasto")

            if self.exeption_id and self.exeption_id.skip_exception:
                with_exception = 'according'

            amount_total = 0
            for line in self.expenses_ids:
                amount_total += line.total_amount
                if line.nb_attachment == 0:
                    raise ValidationError(f"""Debe agregar comprobantes de sus gastos, el gasto {line.name} no tiene adjuntos.""")

            if amount_total == 0 and has_employee_balance:
                raise ValidationError("El total de gastos no puede ser 0, por favor revise los gastos agregados.")

            if has_employee_balance:
                raise ValidationError("No puede enviar a liquidar, aun tiene saldo en control del empleado que debe ser tratado")
                
            if self.expenses_ids:
                self.create_report_expenses(with_exception)
                self.send_email(next_state)

            if not self.expenses_ids and not has_employee_balance:
                next_state = 'finalized'
                
        if next_state == 'canceled' and not self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
            if self.env.user.id not in [self.employee_id.user_id.id, self.assign_to_id.user_id.id, self.boss_id.user_id.id]:
                raise ValidationError("Solo el empleado que solicita, el aprobador de viaticos o la persona asignada puede cancelar una solicitud")

        self.state = next_state

    def send_email_hotel(self):
        ctis_name = ''
        if not self.lodging_details_ids:
            raise ValidationError("Debe agregar al menos un detalle de hospedaje para enviar la solicitud.")

        # Generación de filas de la tabla
        table_rows = []
        for lodging in self.lodging_details_ids:
            table_rows.append(f"""
            <tr>
                <td style="padding: 10px 12px; border-bottom: 1px solid #E2E8F0; font-size: 13px; color: #334155; text-align: center;">
                    {lodging.cti_id.ref or ''}
                </td>
                <td style="padding: 10px 12px; border-bottom: 1px solid #E2E8F0; font-size: 13px; color: #334155; text-align: left;">
                    {lodging.lodging_id.name or ''}
                </td>
                <td style="padding: 10px 12px; border-bottom: 1px solid #E2E8F0; font-size: 13px; color: #334155; text-align: center;">
                    {lodging.check_in_date.strftime("%d/%m/%Y") or ''}
                </td>
                <td style="padding: 10px 12px; border-bottom: 1px solid #E2E8F0; font-size: 13px; color: #334155; text-align: center;">
                    {lodging.check_out_date.strftime("%d/%m/%Y") or ''}
                </td>
                <td style="padding: 10px 12px; border-bottom: 1px solid #E2E8F0; font-size: 13px; color: #334155; text-align: left;">
                    {lodging.observations or '-'}
                </td>
            </tr>
            """)

        rows_html = "".join(table_rows)

        table_body = f"""
        <table border="0" cellpadding="0" cellspacing="0" width="100%" style="border-collapse: collapse; margin-top: 15px; margin-bottom: 20px;">
            <thead>
                <tr style="background-color: #2C3E50; color: #ffffff;">
                    <th style="padding: 10px 12px; font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: center;">Estación</th>
                    <th style="padding: 10px 12px; font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: left;">Hospedaje</th>
                    <th style="padding: 10px 12px; font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: center;">Entrada</th>
                    <th style="padding: 10px 12px; font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: center;">Salida</th>
                    <th style="padding: 10px 12px; font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: left;">Observaciones</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table>
        """

        body = f"""
        <div style="background-color: #F8FAFC; width: 100%; margin: 0; padding: 30px 0; font-family: Arial, sans-serif;">
            <!--[if mso]>
            <table align="center" border="0" cellspacing="0" cellpadding="0" width="600">
            <tr>
            <td align="center" valign="top" width="600">
            <![endif]-->
            <table border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px; margin: 0 auto; background-color: #ffffff; border: 1px solid #E2E8F0; border-radius: 8px; overflow: hidden; border-collapse: separate;">
                <tbody>
                    <!-- HEADER -->
                    <tr>
                        <td style="padding: 24px 25px 15px 25px; background-color: #ffffff; border-bottom: 2px solid #F1F5F9;">
                            <h2 style="font-size: 20px; font-weight: bold; color: #1E293B; margin: 0;">
                                Información de Hospedaje
                            </h2>
                        </td>
                    </tr>
                    <!-- CONTENT -->
                    <tr>
                        <td style="padding: 20px 25px; font-size: 14px; line-height: 1.6; color: #334155;">
                            <p style="margin: 0 0 15px 0;">
                                Estimado(a),
                            </p>
                            <p style="margin: 0 0 15px 0;">
                                Se ha generado una nueva solicitud de hospedaje asociada a la solicitud de viáticos <strong>{self.name}</strong> por parte de <strong>{self.assign_to_id.name}</strong>.
                            </p>
                            <p style="margin: 0 0 10px 0; font-weight: bold; color: #1E293B;">
                                Detalles de la reserva:
                            </p>
                            
                            {table_body}
                            
                            <p style="margin: 20px 0 0 0;">
                                Saludos cordiales,<br/>
                                <strong>Sistema de Gestión de Viáticos</strong>
                            </p>
                        </td>
                    </tr>
                    <!-- FOOTER -->
                    <tr>
                        <td style="padding: 15px 25px; background-color: #F8FAFC; border-top: 1px solid #E2E8F0; text-align: center; font-size: 12px; color: #94A3B8;">
                            Este es un mensaje automático, por favor no responda directamente a este correo.
                        </td>
                    </tr>
                </tbody>
            </table>
            <!--[if mso]>
            </td>
            </tr>
            </table>
            <![endif]-->
        </div>
        """

        mail = self.env['mail.mail'].sudo().create({
            'subject': f"Solicitud de hospedaje creada test",
            'model': self._name,
            'res_id': self.id,
            'body_html': body,
            'email_from': self.assign_to_id.user_id.login,
            'email_to': 'esevilla@cmairlines.com',
            'email_cc': 'rosa@cmairlines.com',
            'reply_to': self.assign_to_id.user_id.login
        })
        mail.send()

    def create_ticket_request(self):
        program_id = self.env['cm.ticket.request.program'].search([('code','=','VIAT')])
        for line in self.tickets_request_ids:
            if line.ticket_type_request == 'internal':
                vals = {
                    'airline_id': line.airline_id.id,
                    'program_id': program_id.id,
                    'program_code': program_id.code,
                    'user_id': self.assign_to_id.user_id.id,
                    'boss_id': self.boss_id.id,
                    'request_type': line.request_type
                }

                req_ticket_id = self.env['cm.ticket.request'].sudo().create(vals)
                line.list_routes_ids.write({'request_id': req_ticket_id.id})

                attachment_id = False
                attachment_name = False
                if line.passport_file:
                    attachment_id = line.passport_file
                    attachment_name = line.passport_file_name
                else:
                    attachment_id = self.assign_to_id.id_card
                    attachment_name = f'Id/Pasaporte {self.assign_to_id.name}'

                if not attachment_id:
                    raise ValidationError("Debe agregar fotocopia de su identidad o pasaporte en su solicitud de boletos aereos.")

                passenge_id = self.env['cm.ticket.request.line'].sudo().create({
                    'employee_id': self.assign_to_id.id,
                    'passenger_type': 'internal',
                    'request_id': req_ticket_id.id,
                    'more_luggage': line.more_luggage,
                    'id_file': attachment_id,
                    'id_file_name': attachment_name,
                    'class_name': 'noRev',
                    'description': self.purpose
                })
                
                line.request_ticket_id = req_ticket_id.id
                passenge_id.get_data()
                req_ticket_id.with_context({'state':'send'}).change_state()

    def send_email(self, state):
        base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url')
        show_button = True
        title = f"<h2>Solicitud de aprobación de viaticos</h2>"
        if state == 'required':
            base_url += '/web#id=%d&view_type=form&model=%s' % (self.id, self._name)
            for_user = self.boss_id.name
            email_to = self.boss_id.user_id.login
            message_txt = f"""El colaborador {self.assign_to_id.name} ha creado una solicitud de viaticos que necesita de su aprobación"""
            subject = 'Solicitud de viaticos'

        if state == 'exception':
            base_url += '/web#id=%d&view_type=form&model=%s' % (self.id, self._name)
            for_user = self.boss_id.name
            email_to = self.boss_id.user_id.login
            message_txt = f"""El colaborador {self.assign_to_id.name} ha solicituado una exepcion en su liquidacion de viaticos que necesita de su aprobación"""
            subject = 'Solicitud de viaticos motivo exepcional'
            title = f"<h2>Solicitud de reembolso de viaticos</h2>"

            mail = self.env['mail.mail'].sudo().create({
                'subject': "Liquidacion excepcional",
                'body_html': f"""<p>Su liquidacion de viaticos se encuentra en el estado de liquidacion excepcional, comuniquese con su jefe inmediato para poder resolver su liquidacion con monto gastado superior al asignado</p>""",
                'email_to': self.assign_to_id.user_id.login,
            })
            mail.send()

        if state == 'approved':
            base_url += '/web#id=%d&view_type=form&model=%s' % (self.id, self._name)
            for_user = 'EDUARDO SEVILLA COELLO'
            email_to = 'esevilla@cmairlines.com,contabilidad@cmairlines.com'
            message_txt = f"""El colaborador {self.assign_to_id.name} ha creado una solicitud de viaticos que necesita de su aprobación"""
            subject = 'Solicitud de viaticos'

        if state == 'refund':
            base_url += '/web#id=%d&view_type=form&model=%s' % (self.id, self._name)
            for_user = 'EDUARDO SEVILLA COELLO'
            email_to = 'esevilla@cmairlines.com'
            message_txt = f"""{self.boss_id.name} ha aprobado un reembolso para el empleado {self.assign_to_id.name} de la solicitud de viaticos {self.name}."""
            subject = 'Reembolso de viaticos'
            title = f"<h2>Reembolso Aprobado</h2>"

        if state == 'assigned':
            base_url += '/web#id=%d&view_type=form&model=%s' % (self.id, self._name)
            for_user = self.assign_to_id.name
            email_to = self.assign_to_id.user_id.login
            message_txt = f"""Su solicitud de viaticos ha sido asignada a su cuenta. Recuerde que tiene 3 dias habiles despues de su fecha de regreso para realizar su liquidación a travez de odoo, debera hacer entrega de sus comprobantes de gastos o depositos realizados por dinero sobrante de manera fisica al area de finanzas. Todo comprobante debera ser en la moneda original de la solicitud"""
            subject = 'Asignación de viaticos'
            title = f"<h2>Asignación de viaticos</h2>"
            show_button = False

        if state == 'pending':
            for_user = self.assign_to_id.expense_manager_id.name
            email_to = self.assign_to_id.expense_manager_id.login
            message_txt = f"""Se ha creado un reporte de gastos del empleado {self.assign_to_id.name} para su revisión."""
            subject = 'Reporte de gastos creado'
            title = "<h2>Reporte de gastos creado</h2>"

            expense_sheet_id = self.env['expenses.sheet.request'].search([('request_id','=',self.id)])
            base_url += '/web#id=%d&view_type=form&model=%s' % (expense_sheet_id.id, expense_sheet_id._name)

        button_html = ""
        if show_button:
            button_html = f"""
            <div style="margin: 16px 0px 16px 0px;">
                <a href="{base_url}"
                    style="background-color: #875A7B; padding: 8px 16px 8px 16px; text-decoration: none; color: #fff; border-radius: 5px; font-size: 13px;">Ver registro</a>
            </div>
            """
        
        body = f"""
            <div style="background-color: #F1F1F1; width: 100%; margin: 0; padding: 20px 0; font-family: Arial, sans-serif;">
                <!--[if mso]>
                <table align="center" border="0" cellspacing="0" cellpadding="0" width="600">
                <tr>
                <td align="center" valign="top" width="600">
                <![endif]-->
                <table border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px; margin: 0 auto; background-color: #ffffff; border: 1px solid #e0e0e0; table-layout: fixed;">
                    <tbody>
                        <!-- HEADER -->
                        <tr>
                            <td style="padding: 20px 25px 10px 25px; width: 550px; word-wrap: break-word;">
                                <div style="font-size: 18px; font-weight: bold; color: #2C3E50; margin: 0;">
                                    {title}
                                </div>
                                <div style="border-bottom: 1px solid #CCCCCC; margin-top: 10px; margin-bottom: 5px;"></div>
                            </td>
                        </tr>
                        <!-- CONTENT -->
                        <tr>
                            <td style="padding: 15px 25px; width: 550px; font-size: 14px; line-height: 1.6; color: #333333; word-wrap: break-word; overflow-wrap: break-word; white-space: normal;">
                                <p style="margin: 0 0 12px 0; font-size: 14px; line-height: 1.6; color: #333333;">
                                    Estimado(a) <strong>{for_user}</strong>,
                                </p>
                                <p style="margin: 0 0 12px 0; font-size: 14px; line-height: 1.6; color: #333333; text-align: left; white-space: normal;">
                                    {message_txt}
                                </p>
                                {button_html}
                                <p style="margin: 15px 0 0 0; font-size: 14px; line-height: 1.6; color: #333333;">
                                    Saludos,
                                </p>
                            </td>
                        </tr>
                        <!-- FOOTER -->
                        <tr>
                            <td style="padding: 10px 25px 20px 25px; width: 550px;">
                                <div style="border-bottom: 1px solid #CCCCCC; margin-bottom: 5px;"></div>
                            </td>
                        </tr>
                    </tbody>
                </table>
                <!--[if mso]>
                </td>
                </tr>
                </table>
                <![endif]-->
            </div>
            """

        mail_values = {
            'body_html': body,
            'email_to': email_to,
            'subject': subject,
        }
        mail = self.env['mail.mail'].sudo().create(mail_values)
        mail.send()

    def create_report_expenses(self, with_exception=False):
        expense_sheet_id = self.env['expenses.sheet.request'].search([('request_id','=',self.id)])
        if expense_sheet_id:
            expense_sheet_id.unlink()

        sheet_obj = self.env['expenses.sheet.request']
        sequence_id = self.env.ref('cm_expenses_request.expenses_sheet_request_sequence')
        vals = {
            'employee_id': self.assign_to_id.id,
            'user_id': self.assign_to_id.expense_manager_id.id,
            'request_id': self.id,
            'name': f"""Liq. de viaticos {self.assign_to_id.name} ({self.name})""",
            'state': 'sent',
            'number': sequence_id.next_by_id()
        }

        if with_exception:
            if self.exeption_id.skip_exception:
                vals['exception_solution'] = 'according'
            else:
                vals['exception_solution'] = with_exception
                if with_exception == 'exception':
                    vals['refund'] = True
                
            vals['exeption_id'] = self.exeption_id.id
            vals['description'] = self.description or self.exeption_id.name

        sheet_id = sheet_obj.create(vals)
        self.expenses_ids.write({'expense_sheet_req_id': sheet_id.id, 'state': 'submitted'})
        

    def show_expenses_report(self):
        expense_sheet_id = self.env['expenses.sheet.request'].search([('request_id','=',self.id)])
        if expense_sheet_id:
            self.ensure_one()
            return {
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'views': [[False, "form"]],
                'res_model': 'expenses.sheet.request',
                'target': 'current',
                'res_id': expense_sheet_id.id
            }

    def show_expenses_debit(self):
        debit_ids = self.env['debit.credit'].search([('request_id','=',self.id)])
        self.ensure_one()
        if len(debit_ids) == 1:
            return {
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'views': [[False, "form"]],
                'res_model': 'debit.credit',
                'target': 'current',
                'res_id': debit_ids.id
            }
        if len(debit_ids) > 1:
            return {
                'type': 'ir.actions.act_window',
                'view_mode': 'list',
                'views': [(False, 'list'), (False, 'form')],
                'res_model': 'debit.credit',
                'target': 'current',
                'domain': [('id', 'in', debit_ids.ids)]
            }

    def show_expenses_deposit(self):
        deposit_ids = self.env['banks.deposit'].search([('request_id','=',self.id),('state','=','validated')])
        self.ensure_one()
        if len(deposit_ids) == 1:
            return {
                'type': 'ir.actions.act_window',
                'view_mode': 'form',
                'views': [[False, "form"]],
                'res_model': 'banks.deposit',
                'target': 'current',
                'res_id': deposit_ids.id
            }
        if len(deposit_ids) > 1:
            return {
                'type': 'ir.actions.act_window',
                'view_mode': 'list',
                'views': [(False, 'list'), (False, 'form')],
                'res_model': 'banks.deposit',
                'target': 'current',
                'domain': [('id', 'in', deposit_ids.ids)]
            }

    def unlink(self):
        if self.state != 'draft' and not self.direct_settlement:
            raise ValidationError("Solo puede borrar solicitudes en estado borrador")

        if self.state != 'assigned' and self.direct_settlement:
            raise ValidationError("Para liquidaciones directas solo se puede borrar en estado otorgado.")
        return super(expensesRequest, self).unlink()

    def approve_exception(self):
        if not self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
            if self.boss_id.user_id.id != self.env.user.id:
                raise ValidationError("Solo el aprobador de viaticos para este empleado puede aprobar en esta solicitud")
        self.write({'state':'finalized', 'refund_state': 'without_refund'})
        self.send_email('refund')
        self.create_report_expenses(with_exception='exception')

    def reject_exception(self):
        if not self.env.user.has_group("cm_expenses_request.group_expenses_request_manager"):
            if self.boss_id.user_id.id != self.env.user.id:
                raise ValidationError("Solo el aprobador de viaticos para este empleado puede rechazar esta solicitud")
        self.write({'state':'finalized', 'refund_state': 'na'})
        if not self.direct_settlement:
            self.create_report_expenses(with_exception='rejected')

    def cron_review_deadline(self):
        pending_expenses_ids = self.search([('state','=','assigned'),('notification_sent','=',False)])
        actual_date = self.get_local_datetime(datetime.now()).date()
        for exp in pending_expenses_ids:
            expense_sheet_id = self.env['expenses.sheet.request'].search([('request_id','=',exp.id)])
            if actual_date > exp.limit_date and not expense_sheet_id:
                for_user = exp.assign_to_id.name
                email_to = 'legalrh@cmairlines.com,kcastellanos@cmairlines.com'
                message_txt = f"""El empleado <strong>{for_user}</strong> no ha realizado su liquidacion de viaticos con fecha limite <strong>{exp.limit_date.strftime('%d/%m/%Y')}</strong> correspondiente a la solicitud <strong>{exp.name}</strong>.<br></br><br></br>"""
                subject = f'Liquidacion de viaticos no realizada'
                
                body = """
                    <table border="0" cellpadding="0" cellspacing="0" style="padding-top: 16px; background-color: #F1F1F1; font-family:Verdana, Arial,sans-serif; color: #454748; width: 100%; border-collapse:separate;">
                            <tr>
                                <td align="center">
                                    <table border="0" cellpadding="0" cellspacing="0" width="590" style="padding: 16px; background-color: white; border-collapse:separate;">
                                        <tbody>
                                            <!-- HEADER -->
                                            <tr>
                                                <td align="center" style="min-width: 590px;">
                                                    <table border="0" cellpadding="0" cellspacing="0" width="590" style="min-width: 590px; background-color: white; padding: 0px 8px 0px 8px; border-collapse:separate;">
                                                        <tr>
                                                            <td valign="middle" style="font-size: 10px;color:black">
                                                                <span style="font-size: 10px;color:black"><h2>Liquidacion de viaticos no realizada</h2></span><br/>
                                                            </td>
                                                        </tr>
                                                        <tr>
                                                            <td colspan="2" style="text-align:center;">
                                                                <hr width="100%" style="background-color:rgb(204,204,204);border:medium none;clear:both;display:block;font-size:0px;min-height:1px;line-height:0; margin: 16px 0px 16px 0px;"/>
                                                            </td>
                                                        </tr>
                                                    </table>
                                                </td>
                                            </tr>
                                            <!-- CONTENT -->
                                            <tr>
                                                <td align="center" style="min-width: 590px;">
                                                    <table border="0" cellpadding="0" cellspacing="0" width="590" style="min-width: 590px; background-color: white; padding: 0px 8px 0px 8px; border-collapse:separate;">
                                                        <tr>
                                                            <td valign="top" style="font-size: 13px;">
                                                                <div>
                                                                    {message}

                                                                    <strong>Nota:</strong> El incumplimiento en la liquidación de viáticos dentro del plazo establecido podrá dar lugar a la aplicación de las medidas disciplinarias correspondientes.
                                                                    <br></br><br></br>
                                                                    <br/>Saludos<br/>
                                                                </div>
                                                            </td>
                                                        </tr>
                                                        <tr>
                                                            <td style="text-align:center;">
                                                                <hr width="100%" style="background-color:rgb(204,204,204);border:medium none;clear:both;display:block;font-size:0px;min-height:1px;line-height:0; margin: 16px 0px 16px 0px;"/>
                                                            </td>
                                                        </tr>
                                                    </table>
                                                </td>
                                            </tr>
                                        </tbody>
                                    </table>
                                </td>
                            </tr>
                        </table>
                """.format(message=message_txt)

                email_cc = exp.assign_to_id.user_id.login + ',' + exp.boss_id.user_id.login

                mail_values = {
                    'body_html': body,
                    'email_to': email_to,
                    'email_cc': email_cc,
                    'subject': subject,
                }
                mail = self.env['mail.mail'].sudo().create(mail_values)
                exp.notification_sent = True
                mail.send()
            
    def update_amounts(self):
        base_USD = self.env.ref('base.USD')
        base_HNL = self.env.ref('base.HNL')
        for exp in self:
            for line in exp.request_details_ids:
                line.get_breakfast_amount()
                line.get_lunch_amount()
                line.get_dinner_amount()
                if line.transport_amount > 0:
                    line.transport_amount = base_USD._convert(
                        line.transport_amount,
                        base_HNL,
                        self.env.company,
                        self.date
                    )
                line.get_total_day()
            exp.calculate_totals()

    def get_local_datetime(self, fecha_dt):
        if not fecha_dt:
            return False

        if isinstance(fecha_dt, str):
            fecha_dt = fields.Datetime.to_datetime(fecha_dt)

        fecha_local = fields.Datetime.context_timestamp(self, fecha_dt)

        return fecha_local.replace(tzinfo=None)

class expensesRequestDetails(models.Model):
    _name = 'cm.expenses.request.details'
    _description = "Detalles Solicitud de viaticos"

    request_id = fields.Many2one('cm.expenses.request',string="Solicitud")
    job_id = fields.Many2one('hr.job',string="Puesto")
    date = fields.Date(string="Fecha")
    breakfast_cti_id = fields.Many2one('cargo.airport',string="Desayuno")
    lunch_cti_id = fields.Many2one('cargo.airport',string="Almuerzo")
    dinner_cti_id = fields.Many2one('cargo.airport',string="Cena")
    breakfast_amount = fields.Float(string="Monto Desayuno")
    lunch_amount = fields.Float(string="Monto Almuerzo")
    dinner_amount = fields.Float(string="Monto Cena")
    currency_id = fields.Many2one('res.currency',string="Moneda")

    need_transport = fields.Boolean(string="Necesita transporte?")
    transport_cti_id = fields.Many2one('cargo.airport',string="Ciudad")
    transport_time = fields.Selection([('day','Dia'),('night','Noche'),('morning','Mañana')],string="Jornada",default="day")
    transport_route_id = fields.Many2one('transport.distribution.cobus',string="Ruta para transporte")
    transport_amount = fields.Float(string="Transporte")

    tax_amount = fields.Float(string="Impuestos")
    parking_amount = fields.Float(string="Parqueo")
    purchase_amount = fields.Float(string="Compras")
    others_amount = fields.Float(string="Otros")
    total_amount = fields.Float(string="TOTAL")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('need_transport'):
                vals['transport_amount'] = 0.0
        return super().create(vals_list)

    def write(self, vals):
        if 'need_transport' in vals and not vals['need_transport']:
            vals['transport_amount'] = 0.0
        return super().write(vals)

    @api.onchange('need_transport')
    def _onchange_need_transport(self):
        if not self.need_transport:
            self.transport_cti_id = False
            self.transport_route_id = False
            self.transport_time = False
            self.transport_amount = 0.0

    @api.onchange('transport_cti_id')
    def _onchange_transport_cti_id(self):
        self.transport_route_id = False
        self.transport_amount = 0.0
        if self.need_transport and self.transport_cti_id:
            distributions = self.env['transport.distribution.cobus'].search([
                ('cti_id', '=', self.transport_cti_id.id)
            ])
            if len(distributions) == 1:
                self.transport_route_id = distributions.id

    @api.onchange('need_transport', 'transport_route_id', 'transport_time')
    def _onchange_transport_route_or_time(self):
        if not self.need_transport:
            self.transport_amount = 0.0
            return

        self.transport_amount = 0.0
        if self.transport_route_id and self.transport_time:
            if self.transport_time == 'day':
                self.transport_amount = self.transport_route_id.day_amount
            elif self.transport_time == 'night':
                self.transport_amount = self.transport_route_id.night_amount
            elif self.transport_time == 'morning':
                self.transport_amount = self.transport_route_id.morning_amount

    
    @api.onchange('breakfast_amount','lunch_amount','dinner_amount','transport_amount','tax_amount','parking_amount','purchase_amount','others_amount')
    def get_total_day(self):
        self.total_amount = self.breakfast_amount + self.lunch_amount + self.dinner_amount + self.transport_amount + self.tax_amount + self.parking_amount + self.purchase_amount + self.others_amount

    @api.onchange('breakfast_cti_id')
    def get_breakfast_amount(self):
        amount = 0
        if self.breakfast_cti_id:
            amount = self.get_amount(self.breakfast_cti_id, 'breakfast')
        self.breakfast_amount = amount

    @api.onchange('lunch_cti_id')
    def get_lunch_amount(self):
        amount = 0
        if self.lunch_cti_id:
            amount = self.get_amount(self.lunch_cti_id, 'lunch')
        self.lunch_amount = amount

    @api.onchange('dinner_cti_id')
    def get_dinner_amount(self):
        amount = 0
        if self.dinner_cti_id:
            amount = self.get_amount(self.dinner_cti_id, 'dinner')
        self.dinner_amount = amount

    def get_amount(self, cti, food_time):
        conf_ids = self.env['conf.expenses.request'].search([])
        base_USD = self.env.ref('base.USD')
        base_HNL = self.env.ref('base.HNL')
        amount = 0
        for conf in conf_ids:
            conf_job_id = conf.job_ids.filtered(lambda job: job.id == self.job_id.id)
            if conf_job_id:
                for line in conf.details_expenses_ids:

                    if cti.id in line.ctis_ids.ids:
                        if line.currency_id.id != self.currency_id.id:
                            raise ValidationError(f"No se puede solicitar viaticos de alimentacion en {line.currency_id.currency_unit_label} si la solicitud esta en {self.currency_id.currency_unit_label}")
                        
                        if food_time == 'breakfast':
                            amount = line.breakfast_amount
                        elif food_time == 'lunch':
                            amount = line.lunch_amount
                        elif food_time == 'dinner':
                            amount = line.dinner_amount

                        # if line.currency_id.id == base_USD.id:
                        #     amount = base_USD._convert(
                        #         amount,
                        #         base_HNL,
                        #         self.env.company,
                        #         self.date
                        #     )
                        return amount

class lodgingRequest(models.Model):
    _name = 'cm.expenses.request.lodging'
    _description = "Detalles de Hospedaje"

    request_id = fields.Many2one('cm.expenses.request',string="Solicitud")
    cti_id = fields.Many2one('cargo.airport',string="Estacion")
    check_in_date = fields.Date(string="Fecha de ingreso")
    check_out_date = fields.Date(string="Fecha de salida")
    job_id = fields.Many2one('hr.job',string="Puesto")
    lodging_id = fields.Many2one('expense.lodging.cobus',string="Lugar de hospedaje")
    allow_lodging_ids = fields.Many2many('expense.lodging.cobus',string="Hospedajes permitidos")
    observations = fields.Char(string="Observaciones")
    status = fields.Selection([('active','Confirmado'),('canceled','Cancelado')],string="Estado",default='active')

    @api.onchange('job_id','cti_id')
    def get_employee_data(self):
        if not self.cti_id:
            self.allow_lodging_ids = False
            return

        conf_id = self.env['conf.expenses.request'].search([('job_ids', 'in', self.job_id.ids)])
        if conf_id:
            allow_lodgings_ids = self.env['cm.lodging.availables'].search([('cti_id', '=', self.cti_id.id)]).mapped('lodging_ids')
            self.allow_lodging_ids = allow_lodgings_ids