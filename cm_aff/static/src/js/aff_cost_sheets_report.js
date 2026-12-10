/** @odoo-module **/
import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class AffCostSheetsReport extends Component {
    static template = "cm_aff.AffCostSheetsReportTemplate";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");

        this.state = useState({
            rows: [],
            expandedSheets: {},
            expandedAircrafts: {},
            filters: {
                search: "",
                cost_type: "",
            },
        });

        this.state = useState({
            rows: [],
            expandedSheets: {},
            expandedAircrafts: {},
            filters: {
                search: "",
                cost_type: "",
                date_from: "",
                date_to: "",
            },
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    async loadData() {
        const result = await this.orm.call(
            "aff.cost.sheets.custom.report",
            "get_report_data",
            [this.state.filters]
        );
        this.state.rows = result.rows || [];
    }

    toggleSheet(key) {
        this.state.expandedSheets[key] = !this.state.expandedSheets[key];
    }

    toggleAircraft(key) {
        this.state.expandedAircrafts[key] = !this.state.expandedAircrafts[key];
    }

    async onApplyFilters() {
        await this.loadData();
    }

    async openRecord(costLine) {
        const act = await this.orm.call(
            "aff.cost.sheets.custom.report",
            "get_open_record_action",
            [costLine.res_model, costLine.res_id]
        );
        return this.action.doAction(act);
    }

    exportPdf() {
        return this.action.doAction({
            type: "ir.actions.report",
            report_type: "qweb-pdf",
            report_name: "cm_aff.report_aff_cost_sheets_pdf",
            report_file: "cm_aff.report_aff_cost_sheets_pdf",
            data: { filters: this.state.filters },
        });
    }

    exportXlsx() {
        const params = encodeURIComponent(JSON.stringify(this.state.filters));
        window.location.href = `/aff_cost_sheets/export_xlsx?filters=${params}`;
    }
}

registry.category("actions").add("cm_aff.aff_cost_sheets_report", AffCostSheetsReport);