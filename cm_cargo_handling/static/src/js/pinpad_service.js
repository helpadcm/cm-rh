/** @odoo-module **/

import { registry } from "@web/core/registry";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

// 8.1 Configuración Inicial
const APIBaseURI = "http://localhost:5055/";

// 8.2 Función para Generar RequestID[cite: 4]
function createUUID() {
    const chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
    let id = "";
    for (let i = 0; i < 15; i++) {
        id += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return id;
}

// 8.3 Funciones Genéricas para Llamadas al API[cite: 5]
function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

async function PollForResult(MethodName) {
    const url = APIBaseURI + MethodName + "/";
    while (true) {
        const response = await fetch(url);
        const data = await response.json();
        if (data.Result !== "Running") {
            return data; // Resultado final[cite: 5]
        }
        await sleep(500); // Esperar 500ms antes de reintentar[cite: 5]
    }
}

async function CallAPIMethod(MethodName, JSONBodyContent, onPinpadActivated) {
    // Paso 1: POST para iniciar la operación[cite: 5]
    const url = APIBaseURI + MethodName + "/";
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json; charset=utf-8" },
        body: JSONBodyContent,
    });
    const data = await response.json();

    if (data.Status === "OK") {
        if (typeof onPinpadActivated === "function") {
            onPinpadActivated(data.StatusMessage);
        }
        // Paso 2: GET polling hasta obtener resultado final[cite: 5]
        return await PollForResult(MethodName);
    } else {
        throw new Error(data.StatusMessage || "No se pudo iniciar la operación en el PinPad");
    }
}

// 8.4 Acción Cliente de Odoo: Realizar Venta y actualizar registro sin recargar
async function pinpadIniciarOperacion(env, action) {
    const {
        pos_transaction_id,
        amount,
        tax1_amount,
        currency_code,
        record_id,
        model,
    } = action.params;

    const notification = env.services.notification;
    const orm = env.services.orm;
    const dialog = env.services.dialog;

    // Estructura exacta del ejemplo 8.4
    const payload = JSON.stringify({
        RequestID: createUUID(),
        POSTransactionID: pos_transaction_id || "INV-001",
        TimeOutSeconds: 30,
        TransactionType: "Sale",
        TransactionAmount: Number(amount || 0),
        Tax1Amount: Number(tax1_amount || 0),
        Tax2Amount: 0.00,
        TipAmount: 0.00,
        Quotas: 0,
        CashBackAmount: 0.00,
        CurrencyCode: currency_code || "", // Vacío = moneda por defecto del terminal[cite: 3, 6]
        PrintReceipt: true,
    });

    let closeWaitingNotif = null;

    try {
        const result = await CallAPIMethod("Transaction", payload, (statusMsg) => {
            closeWaitingNotif = notification.add(
                statusMsg || "ACTIVANDO PINPAD...",
                { type: "info", sticky: true }
            );
        });

        if (typeof closeWaitingNotif === "function") {
            closeWaitingNotif();
        }

        // 1. Enviar siempre el resultado a Python (aprobada o rechazada)
        await orm.call(model, "action_confirmar_respuesta_pinpad", [[record_id], result]);

        // 2. Actualizar el campo result_pos en el formulario abierto SIN recargar la vista
        const currentController = env.services.action.currentController;
        const rootRecord =
            currentController?.getLocalState?.()?.model?.root ||
            currentController?.props?.state?.model?.root;

        if (rootRecord && typeof rootRecord.load === "function") {
            await rootRecord.load();
        }

        // 3. Mostrar confirmación o ventana emergente según el resultado[cite: 6]
        if (result.Result === "Aproved") {
            console.log(result)
            notification.add(
                `Venta aprobada! Autorización: ${result.AuthorizationCode || ""} | Invoice: ${result.Invoice || ""}`,
                { type: "success" }
            );
        } else {
            dialog.add(AlertDialog, {
                title: "Transacción no exitosa",
                body: `La operación no fue aprobada.\n\nEstado: ${result.Result || "Rechazada"}\nMensaje: ${result.ResultMessage || "Transacción declinada"}\nCódigo: ${result.ResponseCode || "N/A"}`,
            });
        }
    } catch (e) {
        if (typeof closeWaitingNotif === "function") {
            closeWaitingNotif();
        }
        dialog.add(AlertDialog, {
            title: "Error de comunicación con PinPad",
            body: e.message || "No se pudo conectar con http://localhost:5055/",
        });
        console.error("Error: " + e.message);
    }
}

// 8.5 Acción Cliente de Odoo: Anular una Transacción[cite: 7]
async function pinpadAnularOperacion(env, action) {
    const {
        pos_transaction_id,
        original_invoice,
        record_id,
        model,
    } = action.params;

    const notification = env.services.notification;
    const orm = env.services.orm;
    const dialog = env.services.dialog;

    // Estructura exacta del ejemplo 8.5[cite: 7]
    const payload = JSON.stringify({
        RequestID: createUUID(),
        POSTransactionID: pos_transaction_id,
        TimeOutSeconds: 30,
        OriginalInvoice: original_invoice,
        PrintReceipt: false,
    });

    let closeWaitingNotif = null;

    try {
        const result = await CallAPIMethod("VoidTransaction", payload, (statusMsg) => {
            closeWaitingNotif = notification.add(
                statusMsg || "PROCESANDO ANULACIÓN EN PINPAD...",
                { type: "info", sticky: true }
            );
        });

        if (typeof closeWaitingNotif === "function") {
            closeWaitingNotif();
        }

        // 1. Enviar resultado de la anulación a Python
        await orm.call(model, "action_confirmar_anulacion_pinpad", [[record_id], result]);

        // 2. Actualizar el formulario abierto sin recargar la página
        const currentController = env.services.action.currentController;
        const rootRecord =
            currentController?.getLocalState?.()?.model?.root ||
            currentController?.props?.state?.model?.root;

        if (rootRecord && typeof rootRecord.load === "function") {
            await rootRecord.load();
        }

        // 3. Notificación o ventana modal según respuesta[cite: 7]
        if (result.Result === "Aproved") {
            notification.add(
                `Anulación exitosa! Auth: ${result.AuthorizationCode || ""}`,
                { type: "success" }
            );
        } else {
            dialog.add(AlertDialog, {
                title: "Anulación no exitosa",
                body: `No se pudo anular la transacción.\n\nEstado: ${result.Result || "Rechazada"}\nMensaje: ${result.ResultMessage || "Error en anulación"}\nCódigo: ${result.ResponseCode || "N/A"}`,
            });
        }
    } catch (e) {
        if (typeof closeWaitingNotif === "function") {
            closeWaitingNotif();
        }
        dialog.add(AlertDialog, {
            title: "Error de comunicación con PinPad",
            body: e.message || "No se pudo conectar con http://localhost:5000/",
        });
        console.error("Error Anulación: " + e.message);
    }
}

registry.category("actions").add("pinpad_anular_operacion", pinpadAnularOperacion);
registry.category("actions").add("pinpad_iniciar_operacion", pinpadIniciarOperacion);