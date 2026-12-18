/** Transaction Junction card payments at the till.
 *
 * The Junction@POS call itself is made by the backend
 * (`pos.payment.method.tj_card_payment`), which owns the terminal URL and
 * converts the amount to minor units; this only drives the payment line:
 * waiting for the terminal, then recording the approval reference.
 */
import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";

export class PaymentTJ extends PaymentInterface {
    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        line.setPaymentStatus("waitingCard");

        let result;
        try {
            result = await this.callPaymentMethod("tj_card_payment", [
                this.payment_method_id.id,
                line.amount,
                line.uuid,
            ]);
        } catch (error) {
            this._showError(
                error?.data?.message ||
                    error?.message ||
                    _t("The terminal could not be reached.")
            );
            return false;
        }

        if (result?.approved) {
            line.payment_ref_no =
                result.transaction_ref || result.approval_code || result.merchant_ref || "";
            line.transaction_id = result.transaction_ref || "";
            return true;
        }
        this._showError(result?.message || _t("The card payment was declined."));
        return false;
    }

    async sendPaymentCancel(line) {
        await super.sendPaymentCancel(...arguments);
        // Junction@POS has no cancel call: drop the line and let the cashier
        // start again rather than leave it waiting on a terminal.
        return true;
    }

    _showError(message) {
        this.dialog.add(AlertDialog, {
            title: _t("Transaction Junction"),
            body: message,
        });
    }
}

registry.category("pos_payment_providers").add("tj", PaymentTJ);
