/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { formatCurrency } from "@web/core/currency";
import { PosOrderAccounting } from "@point_of_sale/app/models/accounting/pos_order_accounting";

/**
 * The "Amount Paid" screen must keep showing the ONE total the customer
 * tendered. After the split, the till company's order only carries its own
 * half of the basket, so the amount is rebuilt from both halves of the
 * mixed basket (the sibling order is handed back by ``read_pos_data``).
 */
patch(PosOrderAccounting.prototype, {
    get paymentAmountInCurrency() {
        if (this.vuma_mixed_split && this.vuma_split_group) {
            const halves = this.models["pos.order"].getAll().filter(
                (o) => o.vuma_mixed_split && o.vuma_split_group === this.vuma_split_group
            );
            const total = halves.reduce((sum, o) => sum + o.totalDue, 0);
            if (total) {
                return formatCurrency(total, this.config.currency_id.id);
            }
        }
        return super.paymentAmountInCurrency;
    },
});
