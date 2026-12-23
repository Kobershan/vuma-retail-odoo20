/** @odoo-module **/
import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

/**
 * Reusable drag-and-drop classification board.
 *
 * Used for Customer Groups, debtor / creditor Groups / Categories /
 * Departments and stock Categories / Departments / Groups.  Several cards
 * can be selected with checkboxes (or Select all shown) and dragged into a
 * column together.
 *
 * Effective drop semantics:
 * - single-assignment columns (stock Categories / Departments): all selected
 *   items are assigned to the target; dropping on Unassigned clears the field;
 * - many-to-many groupings: all selected items are linked to the target,
 *   and unlinked from the source column when moving between groups; dropping
 *   on Unassigned clears that classification for every selected item.
 */
const PARTNER_MODEL = "vuma.partner.classification";

function partnerBoardConfig(options) {
    const isDebtor = options.scope === "debtor";
    const scopeArgs = [options.scope, options.kind];
    return {
        model: PARTNER_MODEL,
        snapshotMethod: "vuma_board_snapshot",
        assignMethod: "vuma_board_assign",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: options.manageAction,
        openModel: "res.partner",
        snapshotArgs: scopeArgs,
        assignArgs: scopeArgs,
        createArgs: scopeArgs,
        title: options.title,
        subtitle: options.subtitle || (
            isDebtor
                ? "Drag one or more customers into a column to allocate them. Select several cards first to move them together."
                : "Drag one or more creditors into a column to allocate them. Select several cards first to move them together."
        ),
        itemPlural: isDebtor ? "customers" : "creditors",
        groupNoun: options.kind,
        searchPlaceholder: isDebtor
            ? "Search name, debtor no, email, phone or city…"
            : "Search name, supplier code, email, phone or city…",
        newNamePlaceholder: options.newNamePlaceholder,
        addButtonLabel: options.addButtonLabel,
        manageLabel: options.manageLabel,
        unassignedHint: `Drop selected cards here to remove them from all ${options.kind} classifications.`,
        emptyGroupHint: `Drop ${isDebtor ? "customers" : "creditors"} here to allocate them to this ${options.kind}.`,
    };
}

const BOARD_CONFIGS = {
    "vuma_retail_ops.customer_group_board": {
        model: "vuma.customer.group",
        snapshotMethod: "vuma_group_board_snapshot",
        assignMethod: "vuma_group_drop_customers",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: "vuma_retail_ops.action_vuma_customer_group",
        openModel: "res.partner",
        snapshotArgs: [],
        assignArgs: [],
        createArgs: [],
        title: "Customer Groups Board",
        subtitle: "Drag one or more customers into a group to allocate them. Select several cards first to move them together; drop on Unassigned to remove them from all groups.",
        itemPlural: "customers",
        groupNoun: "group",
        searchPlaceholder: "Search name, debtor no, email, phone or city…",
        newNamePlaceholder: "New customer group name",
        addButtonLabel: "Add Group",
        manageLabel: "Manage Groups",
        unassignedHint: "Drop selected cards here to remove them from all customer groups.",
        emptyGroupHint: "Drop customers here to allocate them to this group.",
    },
    "vuma_retail_ops.supplier_group_board": {
        model: "vuma.supplier.group",
        snapshotMethod: "vuma_group_board_snapshot",
        assignMethod: "vuma_group_drop_suppliers",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: "vuma_retail_ops.action_vuma_supplier_group",
        openModel: "res.partner",
        snapshotArgs: [],
        assignArgs: [],
        createArgs: [],
        title: "Supplier Groups Board",
        subtitle: "Drag one or more suppliers into a group to allocate them. Select several cards first to move them together; drop on Unassigned to remove them from all groups.",
        itemPlural: "suppliers",
        groupNoun: "group",
        searchPlaceholder: "Search name, supplier code, email, phone or city…",
        newNamePlaceholder: "New supplier group name",
        addButtonLabel: "Add Group",
        manageLabel: "Manage Groups",
        unassignedHint: "Drop selected cards here to remove them from all supplier groups.",
        emptyGroupHint: "Drop suppliers here to allocate them to this group.",
    },
    "vuma_retail_ops.debtor_category_board": partnerBoardConfig({
        scope: "debtor",
        kind: "category",
        title: "Customer Categories Board",
        newNamePlaceholder: "New customer category name",
        addButtonLabel: "Add Category",
        manageLabel: "Manage Categories",
        manageAction: "vuma_retail_ops.action_vuma_debtor_category",
    }),
    "vuma_retail_ops.debtor_department_board": partnerBoardConfig({
        scope: "debtor",
        kind: "department",
        title: "Customer Departments Board",
        newNamePlaceholder: "New customer department name",
        addButtonLabel: "Add Department",
        manageLabel: "Manage Departments",
        manageAction: "vuma_retail_ops.action_vuma_debtor_department",
    }),
    "vuma_retail_ops.creditor_group_board": partnerBoardConfig({
        scope: "creditor",
        kind: "group",
        title: "Creditor Groups Board",
        newNamePlaceholder: "New creditor group name",
        addButtonLabel: "Add Group",
        manageLabel: "Manage Groups",
        manageAction: "vuma_retail_ops.action_vuma_creditor_group",
    }),
    "vuma_retail_ops.creditor_category_board": partnerBoardConfig({
        scope: "creditor",
        kind: "category",
        title: "Creditor Categories Board",
        newNamePlaceholder: "New creditor category name",
        addButtonLabel: "Add Category",
        manageLabel: "Manage Categories",
        manageAction: "vuma_retail_ops.action_vuma_creditor_category",
    }),
    "vuma_retail_ops.creditor_department_board": partnerBoardConfig({
        scope: "creditor",
        kind: "department",
        title: "Creditor Departments Board",
        newNamePlaceholder: "New creditor department name",
        addButtonLabel: "Add Department",
        manageLabel: "Manage Departments",
        manageAction: "vuma_retail_ops.action_vuma_creditor_department",
    }),
    "vuma_retail_ops.stock_category_board": {
        model: "product.category",
        snapshotMethod: "vuma_board_snapshot",
        assignMethod: "vuma_board_assign",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: "product.product_category_action_form",
        openModel: "product.template",
        snapshotArgs: [],
        assignArgs: [],
        createArgs: [],
        title: "Product Categories Board",
        subtitle: "Drag one or more stock items into a category. Each item has one category; select several cards first to move them together.",
        singleAssignment: true,
        itemPlural: "stock items",
        groupNoun: "category",
        searchPlaceholder: "Search product name, code or barcode…",
        newNamePlaceholder: "New product category name",
        addButtonLabel: "Add Category",
        manageLabel: "Manage Categories",
        unassignedHint: "Drop selected cards here to clear their product category.",
        emptyGroupHint: "Drop stock items here to allocate them to this category.",
    },
    "vuma_retail_ops.stock_department_board": {
        model: "vuma.department",
        snapshotMethod: "vuma_board_snapshot",
        assignMethod: "vuma_board_assign",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: "vuma_retail_ops.action_vuma_department",
        openModel: "product.template",
        snapshotArgs: [],
        assignArgs: [],
        createArgs: [],
        title: "Stock Departments Board",
        subtitle: "Drag one or more stock items into a department. Select several cards first to move them together.",
        singleAssignment: true,
        itemPlural: "stock items",
        groupNoun: "department",
        searchPlaceholder: "Search product name, code or barcode…",
        newNamePlaceholder: "New department name",
        addButtonLabel: "Add Department",
        manageLabel: "Manage Departments",
        unassignedHint: "Drop selected cards here to clear their department.",
        emptyGroupHint: "Drop stock items here to allocate them to this department.",
    },
    "vuma_retail_ops.stock_group_board": {
        model: "vuma.stock.group",
        snapshotMethod: "vuma_board_snapshot",
        assignMethod: "vuma_board_assign",
        quickCreateMethod: "vuma_board_quick_create",
        manageAction: "vuma_retail_ops.action_vuma_stock_group",
        openModel: "product.template",
        snapshotArgs: [],
        assignArgs: [],
        createArgs: [],
        title: "Stock Groups Board",
        subtitle: "Drag one or more stock items into a group. A product can belong to more than one stock group; select several cards first to move them together.",
        itemPlural: "stock items",
        groupNoun: "group",
        searchPlaceholder: "Search product name, code or barcode…",
        newNamePlaceholder: "New stock group name",
        addButtonLabel: "Add Group",
        manageLabel: "Manage Groups",
        unassignedHint: "Drop selected cards here to remove them from all stock groups.",
        emptyGroupHint: "Drop stock items here to allocate them to this stock group.",
    },
};

export class ClassificationBoard extends Component {
    static template = "vuma_retail_ops.ClassificationBoard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        const tag = (this.props.action && this.props.action.tag) || "vuma_retail_ops.customer_group_board";
        this.config = BOARD_CONFIGS[tag] || BOARD_CONFIGS["vuma_retail_ops.customer_group_board"];

        this.state = useState({
            loading: true,
            saving: false,
            creating: false,
            error: null,
            groups: [],
            ungrouped: [],
            total: 0,
            shown: 0,
            truncated: false,
            search: "",
            newGroupName: "",
            draggingIds: [],
            dragOver: null,
            selectedIds: [],
        });
        this.searchTimer = null;
        onWillStart(() => this.load());
        onWillUnmount(() => {
            if (this.searchTimer) {
                clearTimeout(this.searchTimer);
                this.searchTimer = null;
            }
        });
    }

    formatError(error) {
        return (
            (error && error.data && error.data.message) ||
            (error && error.message) ||
            _t("The action could not be completed.")
        );
    }

    normalizeSnapshot(data) {
        const groups = (data.groups || []).map((group) => {
            const items = group.items || group.customers || [];
            return {
                ...group,
                items,
                count: group.count !== undefined
                    ? group.count
                    : (group.partner_count !== undefined ? group.partner_count : items.length),
            };
        });
        return {
            groups,
            ungrouped: data.ungrouped || [],
            total: data.total_items !== undefined
                ? data.total_items
                : (data.total_customers || 0),
            shown: data.shown_items !== undefined
                ? data.shown_items
                : (data.shown_customers || 0),
            truncated: Boolean(data.truncated),
        };
    }

    async load(silent = false) {
        if (!silent) {
            this.state.loading = true;
        }
        try {
            const args = [
                this.state.search || false,
                500,
                ...(this.config.snapshotArgs || []),
            ];
            const data = await this.orm.call(
                this.config.model,
                this.config.snapshotMethod,
                args
            );
            const normalized = this.normalizeSnapshot(data);
            this.state.groups = normalized.groups;
            this.state.ungrouped = normalized.ungrouped;
            this.state.total = normalized.total;
            this.state.shown = normalized.shown;
            this.state.truncated = normalized.truncated;
            this.state.selectedIds = [];
            this.state.error = null;
        } catch (error) {
            this.state.error = this.formatError(error);
        } finally {
            this.state.loading = false;
        }
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value || "";
        if (this.searchTimer) {
            clearTimeout(this.searchTimer);
        }
        this.searchTimer = setTimeout(() => this.load(true), 300);
    }

    onQuickCreateInput(ev) {
        this.state.newGroupName = ev.target.value || "";
    }

    async onQuickCreate(ev) {
        if (ev) {
            ev.preventDefault();
        }
        const name = (this.state.newGroupName || "").trim();
        if (!name || this.state.creating) {
            return;
        }
        this.state.creating = true;
        try {
            const args = [name, ...(this.config.createArgs || [])];
            const result = await this.orm.call(
                this.config.model,
                this.config.quickCreateMethod,
                args
            );
            this.notification.add(
                (result && result.message) || _t("Created."),
                { type: result && result.existing ? "info" : "success" }
            );
            this.state.newGroupName = "";
            await this.load(true);
        } catch (error) {
            this.notification.add(this.formatError(error), { type: "danger" });
        } finally {
            this.state.creating = false;
        }
    }

    openGroups() {
        this.action.doAction(this.config.manageAction);
    }

    openItem(itemId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: this.config.openModel,
            res_id: itemId,
            view_mode: "form",
            views: [[false, "form"]],
            target: "current",
        });
    }

    onOpenClick(ev, item) {
        ev.stopPropagation();
        this.openItem(item.id);
    }

    onCheckboxClick(ev) {
        ev.stopPropagation();
    }

    onCardClick(ev, item) {
        const tag = ev.target && ev.target.tagName;
        if (tag === "BUTTON" || tag === "INPUT" || tag === "A") {
            return;
        }
        this.toggleSelection(null, item);
    }

    toggleSelection(ev, item) {
        if (ev) {
            ev.stopPropagation();
        }
        const selected = [...this.state.selectedIds];
        const index = selected.indexOf(item.id);
        if (index >= 0) {
            selected.splice(index, 1);
        } else {
            selected.push(item.id);
        }
        this.state.selectedIds = selected;
    }

    selectAllVisible() {
        const ids = new Set();
        for (const item of this.state.ungrouped) {
            ids.add(item.id);
        }
        for (const group of this.state.groups) {
            for (const item of group.items) {
                ids.add(item.id);
            }
        }
        this.state.selectedIds = Array.from(ids);
    }

    clearSelection() {
        this.state.selectedIds = [];
    }

    isSelected(item) {
        return this.state.selectedIds.includes(item.id);
    }

    isDragging(item) {
        return this.state.draggingIds.includes(item.id);
    }

    itemMeta(item) {
        if (item.meta) {
            return item.meta;
        }
        return [item.city, item.area, item.route, item.company]
            .filter(Boolean)
            .join(" · ");
    }

    otherGroupNames(item, currentGroupId) {
        const names = [];
        const ids = item.group_ids || [];
        const labels = item.group_names || [];
        for (let index = 0; index < ids.length; index++) {
            if (ids[index] !== currentGroupId && labels[index]) {
                names.push(labels[index]);
            }
        }
        return names;
    }

    dragKey(groupId) {
        return groupId ? `group-${groupId}` : "ungrouped";
    }

    isDragOver(groupId) {
        return this.state.dragOver === this.dragKey(groupId);
    }

    onDragStart(ev, item, sourceGroupId) {
        const selected = this.state.selectedIds;
        const ids = selected.includes(item.id) ? [...selected] : [item.id];
        const payload = {
            ids,
            sourceGroupId: sourceGroupId || null,
        };
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", JSON.stringify(payload));
        this.state.draggingIds = ids;
    }

    onDragEnd() {
        this.state.draggingIds = [];
        this.state.dragOver = null;
    }

    onDragOver(ev, groupId) {
        ev.preventDefault();
        if (ev.dataTransfer) {
            ev.dataTransfer.dropEffect = "move";
        }
        this.state.dragOver = this.dragKey(groupId);
    }

    onDragLeave(ev, groupId) {
        if (ev.currentTarget && ev.relatedTarget && ev.currentTarget.contains(ev.relatedTarget)) {
            return;
        }
        if (this.state.dragOver === this.dragKey(groupId)) {
            this.state.dragOver = null;
        }
    }

    async onDrop(ev, targetGroupId) {
        ev.preventDefault();
        this.state.dragOver = null;
        let payload = null;
        try {
            payload = JSON.parse(ev.dataTransfer.getData("text/plain") || "{}");
        } catch {
            payload = null;
        }
        if (!payload) {
            return;
        }
        let ids = Array.isArray(payload.ids) ? payload.ids.map(Number).filter(Boolean) : [];
        if (!ids.length && payload.partnerId) {
            ids = [Number(payload.partnerId)];
        }
        if (!ids.length) {
            return;
        }
        const sourceGroupId = payload.sourceGroupId || null;
        const targetId = targetGroupId || null;
        if (sourceGroupId === targetId && !this.config.singleAssignment) {
            return;
        }
        this.state.saving = true;
        try {
            const args = [
                ids,
                targetId,
                sourceGroupId,
                ...(this.config.assignArgs || []),
            ];
            const result = await this.orm.call(
                this.config.model,
                this.config.assignMethod,
                args
            );
            this.notification.add(
                (result && result.message) || _t("Classification updated."),
                { type: "success" }
            );
            this.state.selectedIds = [];
            await this.load(true);
        } catch (error) {
            this.notification.add(this.formatError(error), { type: "danger" });
        } finally {
            this.state.saving = false;
            this.state.draggingIds = [];
        }
    }
}

for (const tag of Object.keys(BOARD_CONFIGS)) {
    registry.category("actions").add(tag, ClassificationBoard);
}
