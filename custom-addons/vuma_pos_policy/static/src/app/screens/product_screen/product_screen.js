/** @odoo-module **/
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";

/**
 * The discount barcode action is registered even when the on-screen discount
 * button is hidden.  Block it here so a till never even shows a manual
 * discount; the server-side constraint remains the final backstop.
 */
patch(ProductScreen.prototype, {
    _barcodeDiscountAction(code) {
        if (!this.pos.config.manual_discount) {
            this.notification.add(
                _t("Manual discounts are disabled at this till."),
                { type: "warning" }
            );
            return;
        }
        return super._barcodeDiscountAction(code);
    },
});
