/** @odoo-module **/
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

patch(ControlButtons.prototype, {
    get vumaLoyaltyEnabled() {
        return Boolean(this.pos.config._vuma_loyalty_enabled);
    },

    /**
     * Ask the external Vuma Loyalty service for this store tenant's wallet,
     * then put a negative redemption line on the order. The server revalidates
     * and posts the redemption when the order syncs.
     */
    async onClickVumaLoyalty() {
        const order = this.pos.getOrder();
        if (!order) {
            return;
        }
        if (!order.partner_id) {
            await this.pos.selectPartner();
        }
        if (!order.partner_id) {
            this.notification.add(
                _t("Select a customer before using Vuma Loyalty."),
                { type: "warning" }
            );
            return;
        }
        const oldLines = order
            .getOrderlines()
            .filter((line) => line.vuma_loyalty_redemption);
        const oldValue = oldLines.reduce(
            (sum, line) => sum - (line.priceIncl || 0),
            0
        );
        const baseTotal = Math.max(0, order.priceIncl + oldValue);
        const info = await this.pos.data.call(
            "vuma.loyalty.connection",
            "pos_get_wallet_info",
            [this.pos.config.id, order.partner_id.id, baseTotal]
        );
        if (!info || !info.enabled) {
            this.dialog.add(AlertDialog, {
                title: _t("Vuma Loyalty"),
                body:
                    (info && info.reason) ||
                    _t("Vuma Loyalty is not available at this till."),
            });
            return;
        }
        if (info.points_balance <= 0 || info.max_redeem_points <= 0) {
            if (oldLines.length) {
                oldLines.forEach((line) => line.delete());
                this.notification.add(
                    _t("Vuma Loyalty points removed from this sale."),
                    { type: "info" }
                );
                return;
            }
            this.dialog.add(AlertDialog, {
                title: _t("Vuma Loyalty - %s", info.shop_name),
                body: _t(
                    "%s has no Vuma Loyalty points available at %s. Points earned at another store can only be used there.",
                    info.member_name,
                    info.shop_name
                ),
            });
            return;
        }
        const startingValue = oldLines.length
            ? oldLines[0].vuma_loyalty_points
            : info.max_redeem_points;
        const points = await makeAwaitable(this.dialog, NumberPopup, {
            title: _t("Vuma Loyalty - %s", info.shop_name),
            subtitle: _t(
                "%s points at this store (worth up to %s). Up to %s points on this sale. Enter 0 to remove points.",
                info.points_balance,
                this.pos.formatCurrency(info.max_redeem_value),
                info.max_redeem_points
            ),
            startingValue: startingValue,
            confirmButtonLabel: _t("Apply points"),
        });
        if (points === undefined || points === null) {
            return;
        }
        const parsed = Math.max(
            0,
            Math.min(parseFloat(points) || 0, info.max_redeem_points)
        );
        if (parsed <= 0) {
            oldLines.forEach((line) => line.delete());
            this.notification.add(
                _t("Vuma Loyalty points removed from this sale."),
                { type: "info" }
            );
            return;
        }
        const quote = await this.pos.data.call(
            "vuma.loyalty.connection",
            "pos_quote_redemption",
            [this.pos.config.id, order.partner_id.id, parsed, baseTotal]
        );
        if (!quote || !quote.ok) {
            this.dialog.add(AlertDialog, {
                title: _t("Vuma Loyalty"),
                body:
                    (quote && quote.error) ||
                    _t("Those points cannot be used on this sale."),
            });
            return;
        }
        const product = this.pos.models["product.product"].get(info.product_id);
        if (!product) {
            this.dialog.add(AlertDialog, {
                title: _t("Vuma Loyalty"),
                body: _t(
                    "The Vuma Loyalty redemption product is not loaded in this till. Ask an administrator to check the till configuration."
                ),
            });
            return;
        }
        oldLines.forEach((line) => line.delete());
        this.pos.models["pos.order.line"].create({
            product_id: product,
            qty: 1,
            price_unit: -quote.value,
            price_type: "manual",
            tax_ids: [],
            vuma_loyalty_redemption: true,
            vuma_loyalty_points: quote.points,
            order_id: order,
        });
        this.notification.add(
            _t(
                "Redeemed %s Vuma Loyalty points for %s at %s.",
                quote.points,
                this.pos.formatCurrency(quote.value),
                info.shop_name
            ),
            { type: "success" }
        );
    },
});
