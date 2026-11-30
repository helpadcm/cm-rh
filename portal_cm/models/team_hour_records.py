import logging
import base64
from odoo import fields, models, api, _
from odoo.exceptions import UserError, ValidationError
from datetime import datetime, timedelta

week_days = ['Lunes','Martes','Miercoles','Jueves','Viernes','Sabado','Domingo']

class teamHourRecord(models.Model):
    _name = 'team.hour.record'
    _description = 'Registro de Horas: Horas reales ingresadas por empleado'
    _order = "date asc"

    @api.model
    def _get_default_type(self):
        type_id =  self.env['hr.turn.types'].search([('default_turn','=',True)])
        return type_id.id

    name = fields.Char(string='Nombre')
    leader_id = fields.Many2one('hr.employee',string="Lider de Equipo")
    responsible_id = fields.Many2one('hr.employee',string="Responsable de Equipo")
    employee_id = fields.Many2one('hr.employee',string="Empleado")
    date = fields.Date(string="Fecha")
    name_day = fields.Char(string="Dia", compute="get_day_name")
    team_id = fields.Many2one('hr.work.teams',string="Equipo")
    schedule1_in_id = fields.Many2one('hr.options.schedules',string="Entrada 1")
    schedule1_out_id = fields.Many2one('hr.options.schedules',string="Salida 1")
    turn_type_a = fields.Many2one('hr.turn.types',string="Tipo Turno A", default=_get_default_type)
    schedule2_in_id = fields.Many2one('hr.options.schedules',string="Entrada 2")
    schedule2_out_id = fields.Many2one('hr.options.schedules',string="Salida 2")
    turn_type_b = fields.Many2one('hr.turn.types',string="Tipo Turno B", default=_get_default_type)
    ordinary_hours = fields.Float(string="Horas Totales")
    oh = fields.Float(string="HO")
    aditional_hours = fields.Float(string="Tiempo adicional")
    state = fields.Selection([('draft','Borrador'),('validated','Validado')],string="Estado",default='draft')
    editable_a = fields.Boolean(string="Editable A",default=True)
    editable_b = fields.Boolean(string="Editable B",default=True)
    note = fields.Text(string="Notas")

    @api.depends('date')
    def get_day_name(self):
        for rec in self:
            if rec.date:
                rec.name_day = week_days[rec.date.weekday()]
            else:
                rec.name_day = ''

    @api.onchange('turn_type_a')
    def send_values_a_turn(self):
        turn_na_id = self.env['hr.options.schedules'].search([('name','=','NA')])
        turn_initial_a_id = self.env['hr.options.schedules'].search([('name','=','800')])
        turn_final_a_id = self.env['hr.options.schedules'].search([('name','=','1200')])
        if self.turn_type_a.opt_turn == '0':
            self.schedule1_in_id = turn_na_id.id
            self.schedule1_out_id = turn_na_id.id
            self.editable_a = False
        else:
            if self.turn_type_a.code in ['VAC','F']:
                self.schedule1_in_id = turn_initial_a_id.id
                self.schedule1_out_id = turn_final_a_id.id
                self.editable_a = False
            else:
                self.editable_a = True
        


    @api.onchange('turn_type_b')
    def send_values_b_turn(self):
        turn_na_id = self.env['hr.options.schedules'].search([('name','=','NA')])
        turn_initial_b_id = self.env['hr.options.schedules'].search([('name','=','1300')])
        turn_final_b_id = self.env['hr.options.schedules'].search([('name','=','1700')])
        if self.turn_type_b.opt_turn == '0':
            self.schedule2_in_id = turn_na_id.id
            self.schedule2_out_id = turn_na_id.id
            self.editable_b = False
        else:
            if self.turn_type_b.code in ['VAC','F']:
                self.schedule2_in_id = turn_initial_b_id.id
                self.schedule2_out_id = turn_final_b_id.id
                self.editable_b =  False
            else:
                self.editable_b = True

    @api.onchange('schedule1_in_id','schedule1_out_id','schedule2_in_id','schedule2_out_id')
    def calculate_data(self):
        for rec in self:
            amount1 = 0
            amount2 = 0
            aditional1 = 4
            aditional2 = 4
            day = rec.date.weekday()
            try:
                amount1 = float(rec.schedule1_out_id.name) - float(rec.schedule1_in_id.name)
            except:
                amount1 = 0
                aditional1 = 0

            try:
                amount2 = float(rec.schedule2_out_id.name) - float(rec.schedule2_in_id.name)
            except:
                amount2 = 0
                aditional2 = 0

            rec.ordinary_hours = (amount1 + amount2) / 100
            if rec.ordinary_hours > 0:
                if rec.date.weekday() in [5,6]:
                    rec.oh = rec.employee_id.sudo().weekend_hours
                else:
                    rec.oh = 8

                if rec.turn_type_a.code == 'VAC' and rec.turn_type_b.code == 'LID':
                    rec.oh = amount1 / 100
                elif rec.turn_type_b.code == 'VAC' and rec.turn_type_a.code == 'LID':
                    rec.oh = amount2 / 100

                if rec.ordinary_hours <= rec.oh:
                    rec.oh = rec.ordinary_hours
                    
                ah = rec.ordinary_hours - rec.oh
                if ah > 0:
                    rec.aditional_hours = ah
                else:
                    rec.aditional_hours = 0
            
            elif rec.ordinary_hours == 0:
                rec.aditional_hours = 0
                rec.oh = 0

    def validate_day(self):
        for rec in self:
            rec_real_id = self.env['hr.turn.registration'].search([('date','=',rec.date),('employee_id','=',rec.employee_id.id),('state','=','draft')])
            if rec_real_id:

                if rec.turn_type_a.code == 'LID':
                    if rec.schedule1_in_id.name != 'NA' or rec.schedule1_out_id.name != 'NA':
                        raise ValidationError(f"No se puede validar un turno de tipo LID en la fecha {rec.date.strftime('%d/%m/%Y')} con horarios de entrada o salida asignados")

                if rec.turn_type_b.code == 'LID':
                    if rec.schedule2_in_id.name != 'NA' or rec.schedule2_out_id.name != 'NA':
                        raise ValidationError(f"No se puede validar un turno de tipo LID en la fecha {rec.date.strftime('%d/%m/%Y')} con horarios de entrada o salida asignados")

                update_vals = {
                    'validated_by_id': self.env.user.id,
                    'turn_type_a':rec.turn_type_a.id, 
                    'schedule1_in_id': rec.schedule1_in_id.id, 
                    'schedule1_out_id': rec.schedule1_out_id.id,
                    'turn_type_b': rec.turn_type_b.id,
                    'schedule2_in_id': rec.schedule2_in_id.id,
                    'schedule2_out_id': rec.schedule2_out_id.id,
                    'note': rec.note,
                    'state': 'validated'
                }
                rec_real_id.write(update_vals)
                rec_real_id.calculate_data()
            else:
                raise ValidationError('No hay registro planificado para la fecha %s del empleado %s o ya esta validado en la planificacion.'%(rec.date.strftime('%d/%m/%Y'), rec.employee_id.name))
            rec.state = 'validated'

    def delete_records(self):
        actual_date = (datetime.now() - timedelta(hours=6))
        # delete_date = False
        delete_date = actual_date.replace(day=25).date()
        # if actual_date.day == 27:
        # if actual_date.day == 12:
        #     delete_date = actual_date.replace(day=10).date()

        if delete_date:
            rec_ids = self.env['team.hour.record'].search([('date','<=',delete_date)])
            if rec_ids:
                self.generate_and_send_report(rec_ids, delete_date)

    @api.model
    def generate_and_send_report(self, rec_ids, delete_date):
        records = (
            self.env['team.hour.record'].browse(rec_ids)
            if isinstance(rec_ids, (list, tuple))
            else rec_ids
        )
        if not records.exists():
            return

        report_ref = 'portal_cm.action_hours_record_cm'
        report_action = self.env.ref(report_ref)

        report_model = self.env['report.portal_cm.hours_record_cm']
        report_data = report_model.get_data(list(records.ids))

        pdf_content, _ = report_action._render_qweb_pdf(
            report_ref,
            res_ids=list(records.ids),
            data={'data': report_data},
        )
        if not pdf_content:
            _logger.warning("El PDF generado está vacío para los registros %s; no se borrarán.", records.ids)
            return

        body = f"""
            <table border="0" cellpadding="0" cellspacing="0" style="padding-top: 16px; background-color: #F1F1F1; font-family: Verdana, Arial, sans-serif; color: #454748; width: 100%; border-collapse: separate;">
                <tr>
                    <td align="center">
                        <table border="0" cellpadding="0" cellspacing="0" width="590" style="padding: 16px; background-color: white; color: #454748; border-collapse: separate;">
                            <tbody>
                                <tr>
                                    <td style="font-size: 13px; line-height: 1.5; padding: 8px;">
                                        A continuación se adjuntan las horas registradas mediante portal a la fecha <strong>{delete_date}</strong>.
                                        <br/><br/>Saludos,<br/>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </td>
                </tr>
            </table>
        """

        # 1. Crear primero el mail.mail para tener su ID disponible
        mail = self.env['mail.mail'].create({
            'subject': f'Horas registradas al dia {datetime.now().date()}',
            'body_html': body,
            'email_to': 'indira@cmairlines.com',
        })

        # 2. Crear el adjunto apuntando directamente a mail.mail (no al registro que se va a eliminar)
        attachment = self.env['ir.attachment'].create({
            'name': f"Horas_registradas_{datetime.now().date()}.pdf",
            'type': 'binary',
            'datas': base64.b64encode(pdf_content),
            'mimetype': 'application/pdf',
            'res_model': 'mail.mail',
            'res_id': mail.id,
        })

        # 3. Asociar el adjunto al correo usando Command.set / (6, 0, [...])
        mail.write({
            'attachment_ids': [(6, 0, [attachment.id])],
        })

        # 4. Enviar y borrar registros solo si hay adjunto válido
        mail.send()
        records.unlink()