/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PosTicketPrinterPlugin } from "@point_of_sale/app/plugins/pos_ticket_printer_plugin";

/**
 * A mixed basket lives on two orders (one per company), so it prints two
 * till slips from a single checkout: the till company's slip first, then
 * the other company's. Both slips come from the server, which knows both
 * halves of the basket and can state the combined total on each of them.
 *
 * Everything else (single-company baskets, basic bills) keeps the normal
 * single-receipt behaviour.
 */
patch(PosTicketPrinterPlugin.prototype, {
    async printOrderReceipt({
        order,
        basic = false,
        printBillActionTriggered = false,
        webFallback = true,
        simplified = false,
    } = {}) {
        if (!order.vuma_mixed_split || basic || simplified) {
            return await super.printOrderReceipt(...arguments);
        }

        const slips = await this.data.call("pos.order", "get_vuma_till_slips", [
            order.id,
            basic,
        ]);
        if (!slips || slips.length < 2) {
            // Not a split basket any more (or the data is not there yet):
            // fall back to the ordinary single receipt.
            return await super.printOrderReceipt(...arguments);
        }

        let lastResult;
        for (const slip of slips) {
            const iframe = await this.generateIframe("point_of_sale.pos_order_receipt", slip);
            lastResult = await this.printWithFallback({ iframe, webFallback });
        }

        // The basket counts as printed once its last slip made it out;
        // `undefined` means the browser fallback printed it.
        if (!printBillActionTriggered && (!lastResult || lastResult.successful)) {
            await this.markReceiptAsPrinted(order);
        } else if (!order.nb_print) {
            order.nb_print = 0;
        }

        if (lastResult?.warningCode) {
            this.displayPrinterWarning(lastResult, _t("Receipt Printer"));
        }

        return lastResult;
    },
});
