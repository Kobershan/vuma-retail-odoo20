/** @odoo-module **/
import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class VehicleTracker extends Component {
    static template = "vuma_retail_ops.VehicleTracker";

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            loading: true,
            refreshing: false,
            error: null,
            users: [],
            generatedAt: "",
            selectedUserId: null,
        });
        onWillStart(() => this.load());
        onMounted(() => {
            this.timer = setInterval(() => this.load(true), 30000);
        });
        onWillUnmount(() => {
            if (this.timer) {
                clearInterval(this.timer);
                this.timer = null;
            }
        });
    }

    async load(silent = false) {
        if (!silent) {
            this.state.loading = true;
        } else {
            this.state.refreshing = true;
        }
        try {
            const data = await this.orm.call(
                "vuma.staff.location",
                "vuma_tracker_snapshot",
                []
            );
            this.state.users = data.users || [];
            this.state.generatedAt = data.generated_at || "";
            const ids = this.state.users.map((user) => user.id);
            if (!this.state.selectedUserId || !ids.includes(this.state.selectedUserId)) {
                const first =
                    this.state.users.find((user) => user.has_location) ||
                    this.state.users[0];
                this.state.selectedUserId = first ? first.id : null;
            }
            this.state.error = null;
        } catch (error) {
            this.state.error =
                error && error.message
                    ? error.message
                    : "Could not load live vehicle positions.";
        } finally {
            this.state.loading = false;
            this.state.refreshing = false;
        }
    }

    get users() {
        return this.state.users || [];
    }

    get locatedCount() {
        return this.users.filter((user) => user.has_location).length;
    }

    get selectedUser() {
        return this.users.find((user) => user.id === this.state.selectedUserId) || null;
    }

    selectUser(id) {
        this.state.selectedUserId = id;
    }

    get mapUrl() {
        const user = this.selectedUser;
        if (!user || !user.has_location) {
            return false;
        }
        const lat = Number(user.latitude || 0);
        const lon = Number(user.longitude || 0);
        if (!lat && !lon) {
            return false;
        }
        const pad = 0.04;
        const bbox = [lon - pad, lat - pad, lon + pad, lat + pad]
            .map((value) => value.toFixed(6))
            .join(",");
        return (
            "https://www.openstreetmap.org/export/embed.html?bbox=" +
            encodeURIComponent(bbox) +
            "&layer=mapnik&marker=" +
            encodeURIComponent(`${lat},${lon}`)
        );
    }

    mapLink(user) {
        if (!user || !user.has_location) {
            return "#";
        }
        return (
            "https://www.openstreetmap.org/?mlat=" +
            user.latitude +
            "&mlon=" +
            user.longitude +
            "#map=16/" +
            user.latitude +
            "/" +
            user.longitude
        );
    }

    formatCoord(value) {
        return Number(value || 0).toFixed(5);
    }

    formatTime(value) {
        if (!value) {
            return "Never";
        }
        try {
            const text = String(value).replace(" ", "T");
            const date = new Date(text.endsWith("Z") ? text : `${text}Z`);
            return date.toLocaleString();
        } catch {
            return String(value);
        }
    }

    formatAge(user) {
        const mins = user.age_minutes;
        if (mins === undefined || mins === null) {
            return "No location yet";
        }
        if (mins < 1) {
            return "Just now";
        }
        if (mins < 60) {
            return `${Math.round(mins)} min ago`;
        }
        const hours = mins / 60;
        if (hours < 24) {
            return `${hours.toFixed(1)} hr ago`;
        }
        return `${Math.round(hours / 24)} day(s) ago`;
    }

    isRecent(user) {
        return (
            user.has_location &&
            user.age_minutes !== null &&
            user.age_minutes !== undefined &&
            user.age_minutes <= 30
        );
    }

    stopStateLabel(state) {
        const labels = {
            pending: "Pending",
            arrived: "Arrived",
            completed: "Completed",
            skipped: "Skipped",
        };
        return labels[state] || state || "";
    }

    routeStateLabel(state) {
        const labels = {
            draft: "Draft",
            planned: "Planned",
            in_progress: "In Progress",
            completed: "Completed",
            cancelled: "Cancelled",
        };
        return labels[state] || state || "";
    }

    progressPercent(route) {
        if (!route || !route.total_stops) {
            return 0;
        }
        return Math.round(((route.completed_stops || 0) * 100) / route.total_stops);
    }
}

registry.category("actions").add("vuma_retail_ops.vehicle_tracker", VehicleTracker);
