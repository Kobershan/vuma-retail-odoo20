(function () {
    "use strict";
    var root = document.getElementById("vumaBagistoDashboard");
    if (!root) return;
    var dataUrl = root.dataset.url || "/vuma/dashboard/data";
    var detailsUrl = root.dataset.detailsUrl || "/vuma/dashboard/details";
    var startInput = document.getElementById("bdStart");
    var endInput = document.getElementById("bdEnd");
    var charts = {};
    var lastCurrency = null;

    function money(value, currency) {
        var cur = currency || lastCurrency || {};
        var symbol = cur.symbol || "R";
        var decimals = (cur.decimal_places !== undefined) ? cur.decimal_places : 2;
        var number = Number(value || 0).toLocaleString(undefined, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        });
        if (cur.position === "after") return number + " " + symbol;
        return symbol + " " + number;
    }

    function num(value) {
        return Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });
    }

    function escapeHtml(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#039;");
    }

    function formatCell(value, column, currency) {
        if (value === null || value === undefined || value === "") return "—";
        if (column.money) return money(value, currency);
        if (column.date) {
            var text = String(value).replace("T", " ");
            return escapeHtml(text.slice(0, 16));
        }
        return escapeHtml(value);
    }

    function progress(value) {
        var v = Number(value || 0);
        var cls = v < 0 ? "bd-down" : "bd-up";
        var arrow = v < 0 ? "▼" : "▲";
        return '<span class="' + cls + '">' + arrow + " " + Math.abs(v).toFixed(2) + "%</span> vs yesterday";
    }

    function setProgress(id, value) {
        var el = document.getElementById(id);
        if (el) el.innerHTML = progress(value);
    }

    function chartColors(count) {
        var palette = ["#598de6", "#34d399", "#fbbf24", "#f87171", "#a78bfa",
                       "#22d3ee", "#fb923c", "#e879f9", "#94a3b8", "#4ade80"];
        var result = [];
        for (var i = 0; i < count; i++) result.push(palette[i % palette.length]);
        return result;
    }

    function bindChartClick(chart, canvasId, handler) {
        var canvas = document.getElementById(canvasId);
        if (!canvas || !chart) return;
        canvas.onclick = function (event) {
            var points = chart.getElementsAtEventForMode(event, "nearest", { intersect: true }, true);
            if (!points.length) return;
            handler(points[0].index, points[0].datasetIndex);
        };
        canvas.style.cursor = "pointer";
    }

    function destroyChart(key) {
        if (charts[key]) {
            charts[key].destroy();
            delete charts[key];
        }
    }

    function baseChartOptions(currency) {
        return {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    labels: { color: "#cfd3de", boxWidth: 12, padding: 14, font: { size: 12 } }
                },
                tooltip: {
                    callbacks: {
                        label: function (context) {
                            var value = context.parsed.y !== undefined ? context.parsed.y : context.parsed;
                            return (context.label || context.dataset.label || "") + ": " + money(value, currency);
                        }
                    }
                }
            }
        };
    }

    function renderSalesChart(data) {
        var canvas = document.getElementById("bdSalesChart");
        if (!canvas || typeof Chart === "undefined") return;
        destroyChart("sales");
        charts.sales = new Chart(canvas.getContext("2d"), {
            type: "bar",
            data: {
                labels: data.chart.labels,
                datasets: [{
                    label: "Sales",
                    data: data.chart.values,
                    backgroundColor: "rgba(89, 141, 230, 0.85)",
                    hoverBackgroundColor: "#3b76d6",
                    borderRadius: 4,
                    barPercentage: 0.6,
                    categoryPercentage: 0.85
                }]
            },
            options: Object.assign({}, baseChartOptions(data.currency), {
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function (context) {
                                return money(context.parsed.y, data.currency);
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { color: "#8a90a0", maxRotation: 0, autoSkip: true, maxTicksLimit: 12 }
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: "rgba(255,255,255,0.06)" },
                        ticks: {
                            color: "#8a90a0",
                            callback: function (value) {
                                var symbol = (data.currency && data.currency.symbol) || "R";
                                return symbol + num(value);
                            }
                        }
                    }
                }
            })
        });
        bindChartClick(charts.sales, "bdSalesChart", function (index) {
            var key = (data.chart.keys || [])[index];
            if (key) openDetails("orders", { key: key });
        });
    }

    function renderCategoryChart(data) {
        var canvas = document.getElementById("bdCategoryChart");
        if (!canvas || typeof Chart === "undefined") return;
        destroyChart("category");
        charts.category = new Chart(canvas.getContext("2d"), {
            type: "doughnut",
            data: {
                labels: data.category_chart.labels,
                datasets: [{
                    data: data.category_chart.values,
                    backgroundColor: chartColors(data.category_chart.values.length),
                    borderColor: "#151820",
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "58%",
                plugins: baseChartOptions(data.currency).plugins
            }
        });
        bindChartClick(charts.category, "bdCategoryChart", function (index) {
            var key = (data.category_chart.keys || [])[index];
            if (key) openDetails("category", { key: key });
        });
    }

    function renderStockChart(data) {
        var canvas = document.getElementById("bdStockChart");
        if (!canvas || typeof Chart === "undefined") return;
        destroyChart("stock");
        charts.stock = new Chart(canvas.getContext("2d"), {
            type: "doughnut",
            data: {
                labels: data.stock_health.labels,
                datasets: [{
                    data: data.stock_health.values,
                    backgroundColor: ["#f87171", "#fbbf24", "#34d399"],
                    borderColor: "#151820",
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "58%",
                plugins: {
                    legend: baseChartOptions(data.currency).plugins.legend,
                    tooltip: {
                        callbacks: {
                            label: function (context) {
                                return context.label + ": " + num(context.parsed) + " product(s)";
                            }
                        }
                    }
                }
            }
        });
        bindChartClick(charts.stock, "bdStockChart", function (index) {
            var key = (data.stock_health.keys || [])[index];
            if (key) openDetails("stock_health", { key: key });
        });
    }

    function renderSalespersonChart(data) {
        var canvas = document.getElementById("bdSalespersonChart");
        if (!canvas || typeof Chart === "undefined") return;
        destroyChart("salesperson");
        var options = baseChartOptions(data.currency);
        options.indexAxis = "y";
        options.plugins.legend = { display: false };
        options.scales = {
            x: {
                beginAtZero: true,
                grid: { color: "rgba(255,255,255,0.06)" },
                ticks: {
                    color: "#8a90a0",
                    callback: function (value) {
                        var symbol = (data.currency && data.currency.symbol) || "R";
                        return symbol + num(value);
                    }
                }
            },
            y: {
                grid: { display: false },
                ticks: { color: "#cfd3de", font: { size: 12 } }
            }
        };
        charts.salesperson = new Chart(canvas.getContext("2d"), {
            type: "bar",
            data: {
                labels: data.salesperson_chart.labels,
                datasets: [{
                    label: "Sales",
                    data: data.salesperson_chart.values,
                    backgroundColor: "rgba(52, 211, 153, 0.8)",
                    hoverBackgroundColor: "#10b981",
                    borderRadius: 4
                }]
            },
            options: options
        });
        bindChartClick(charts.salesperson, "bdSalespersonChart", function (index) {
            var key = (data.salesperson_chart.keys || [])[index];
            if (key) openDetails("salesperson", { key: key });
        });
    }

    function render(data) {
        lastCurrency = data.currency || {};
        var cur = data.currency || {};
        var overall = data.overall || {};
        var today = data.today || {};

        document.getElementById("bdTotalSales").textContent = money(overall.total_sales, cur);
        document.getElementById("bdTotalSalesRange").textContent = data.start + " to " + data.end;
        document.getElementById("bdTotalOrders").textContent = num(overall.total_orders);
        document.getElementById("bdTotalCustomers").textContent = num(overall.total_customers);
        document.getElementById("bdAverageSale").textContent = money(overall.average_sale, cur);
        document.getElementById("bdUnpaidAmount").textContent = money(overall.unpaid_amount, cur);
        document.getElementById("bdUnpaidCount").textContent = num(overall.unpaid_invoices) + " open invoice(s)";

        document.getElementById("bdTodaySales").textContent = money(today.sales, cur);
        document.getElementById("bdTodayOrders").textContent = num(today.orders);
        document.getElementById("bdTodayCustomers").textContent = num(today.customers);
        setProgress("bdTodaySalesProgress", today.sales_progress);
        setProgress("bdTodayOrdersProgress", today.orders_progress);
        setProgress("bdTodayCustomersProgress", today.customers_progress);

        document.getElementById("bdChartTotal").textContent = money(overall.total_sales, cur);
        document.getElementById("bdChartRange").textContent = data.start + " — " + data.end;
        document.getElementById("bdChartOrders").textContent = num(overall.total_orders) + " orders";

        var ordersBody = document.getElementById("bdRecentOrders");
        if (!data.recent_orders.length) {
            ordersBody.innerHTML = '<tr><td colspan="4" class="bd-empty">No orders in this period.</td></tr>';
        } else {
            ordersBody.innerHTML = data.recent_orders.map(function (order) {
                return "<tr><td><strong>" + escapeHtml(order.name) + "</strong></td><td>" +
                    escapeHtml(order.customer) + "</td><td>" +
                    escapeHtml(String(order.date).replace("T", " ").slice(0, 16)) +
                    '</td><td class="bd-right">' + money(order.amount, cur) + "</td></tr>";
            }).join("");
        }

        var products = document.getElementById("bdTopProducts");
        if (!data.top_products.length) {
            products.innerHTML = '<div class="bd-empty">No product sales in this period.</div>';
        } else {
            products.innerHTML = data.top_products.map(function (p) {
                return '<button type="button" class="bd-item bd-item-link" data-product="' + p.id + '">' +
                    '<img class="bd-thumb" src="' + escapeHtml(p.image_url) + '" alt="" loading="lazy"/>' +
                    '<div class="bd-item-main"><div class="bd-item-title">' + escapeHtml(p.name) + '</div>' +
                    '<div class="bd-item-sub">SKU ' + escapeHtml(p.sku || "—") + '</div></div>' +
                    '<div class="bd-item-right"><div class="bd-item-amount">' + money(p.revenue, cur) + '</div>' +
                    '<div class="bd-item-sub">' + num(p.qty) + ' sold</div></div></button>';
            }).join("");
        }

        var customers = document.getElementById("bdTopCustomers");
        if (!data.top_customers.length) {
            customers.innerHTML = '<div class="bd-empty">No customer orders in this period.</div>';
        } else {
            customers.innerHTML = data.top_customers.map(function (c) {
                return '<button type="button" class="bd-item bd-item-link bd-item-plain" data-customer="' + c.id + '">' +
                    '<div class="bd-item-main"><div class="bd-item-title">' + escapeHtml(c.name) + '</div>' +
                    '<div class="bd-item-sub">' + escapeHtml(c.email || "") + '</div></div>' +
                    '<div class="bd-item-right"><div class="bd-item-amount">' + money(c.revenue, cur) + '</div>' +
                    '<div class="bd-item-sub">' + num(c.orders) + ' order(s)</div></div></button>';
            }).join("");
        }

        var stockBody = document.getElementById("bdLowStock");
        if (!data.low_stock.length) {
            stockBody.innerHTML = "";
            document.getElementById("bdLowStockEmpty").style.display = "";
        } else {
            document.getElementById("bdLowStockEmpty").style.display = "none";
            stockBody.innerHTML = data.low_stock.map(function (p) {
                return '<tr class="bd-click-row" data-stock="' + p.id + '"><td><div class="bd-product"><img class="bd-thumb" src="' +
                    escapeHtml(p.image_url) + '" alt="" loading="lazy"/><div><div class="bd-item-title">' +
                    escapeHtml(p.name) + '</div></div></div></td><td>' + escapeHtml(p.sku || "—") +
                    '</td><td class="bd-right">' + money(p.price, cur) + '</td><td class="bd-right">' +
                    '<span class="bd-stock ' + (p.qty <= 0 ? "bd-stock-out" : "bd-stock-low") + '">' +
                    num(p.qty) + '</span></td></tr>';
            }).join("");
        }

        renderSalesChart(data);
        renderCategoryChart(data);
        renderStockChart(data);
        renderSalespersonChart(data);
    }

    // -------------------------------------------------------------- modal
    function modalElement() {
        return document.getElementById("bdModal");
    }

    function closeModal() {
        var modal = modalElement();
        if (modal) modal.style.display = "none";
    }

    function showModalShell(title, sub, bodyHtml) {
        var modal = modalElement();
        modal.style.display = "flex";
        document.getElementById("bdModalTitle").textContent = title || "Details";
        document.getElementById("bdModalSub").textContent = sub || "";
        document.getElementById("bdModalBody").innerHTML = bodyHtml;
    }

    function openDetails(kind, extra) {
        if (!kind) return;
        showModalShell("Loading…", "", '<div class="bd-modal-loading">Loading data…</div>');
        var params = new URLSearchParams();
        params.set("kind", kind);
        params.set("start", startInput.value);
        params.set("end", endInput.value);
        Object.keys(extra || {}).forEach(function (key) {
            if (extra[key] !== undefined && extra[key] !== null && extra[key] !== "") {
                params.set(key, extra[key]);
            }
        });
        fetch(detailsUrl + "?" + params.toString(), {
            credentials: "same-origin",
            headers: { "Accept": "application/json" }
        }).then(function (response) {
            if (!response.ok) throw new Error("HTTP " + response.status);
            return response.json();
        }).then(function (data) {
            if (!data.ok) throw new Error(data.error || "Could not load details");
            renderDetails(data);
        }).catch(function (error) {
            showModalShell("Could not load data", "", '<div class="bd-modal-error">' +
                escapeHtml(error.message) + "</div>");
        });
    }

    function renderDetails(data) {
        var head = "<tr>" + data.columns.map(function (col) {
            return '<th class="' + (col.align === "right" ? "bd-right" : "") + '">' +
                escapeHtml(col.label) + "</th>";
        }).join("") + "</tr>";
        var body;
        if (!data.rows.length) {
            body = '<tr><td colspan="' + data.columns.length +
                '" class="bd-empty">No records found for this selection.</td></tr>';
        } else {
            body = data.rows.map(function (row) {
                return "<tr>" + data.columns.map(function (col) {
                    return '<td class="' + (col.align === "right" ? "bd-right" : "") + '">' +
                        formatCell(row[col.key], col, data.currency) + "</td>";
                }).join("") + "</tr>";
            }).join("");
        }
        showModalShell(data.title, data.count + " record(s)",
            '<div class="bd-table-wrap"><table class="bd-table bd-table-modal"><thead>' +
            head + "</thead><tbody>" + body + "</tbody></table></div>");
    }

    // ----------------------------------------------------------- events
    document.getElementById("bdApply").addEventListener("click", load);

    document.querySelectorAll(".bd-quick button").forEach(function (button) {
        button.addEventListener("click", function () {
            var now = new Date();
            var end = new Date(now.getFullYear(), now.getMonth(), now.getDate());
            var start = new Date(end);
            var range = button.dataset.range;
            if (range === "7") {
                start.setDate(start.getDate() - 6);
            } else if (range === "month") {
                start = new Date(end.getFullYear(), end.getMonth(), 1);
            } else if (range === "year") {
                start = new Date(end.getFullYear(), 0, 1);
            }
            function iso(d) {
                var m = String(d.getMonth() + 1).padStart(2, "0");
                var day = String(d.getDate()).padStart(2, "0");
                return d.getFullYear() + "-" + m + "-" + day;
            }
            startInput.value = iso(start);
            endInput.value = iso(end);
            load();
        });
    });

    document.querySelectorAll("[data-detail]").forEach(function (button) {
        button.addEventListener("click", function () {
            openDetails(button.dataset.detail, {});
        });
    });

    document.getElementById("bdTopProducts").addEventListener("click", function (event) {
        var item = event.target.closest("[data-product]");
        if (item) openDetails("product", { key: item.dataset.product });
    });

    document.getElementById("bdTopCustomers").addEventListener("click", function (event) {
        var item = event.target.closest("[data-customer]");
        if (item) openDetails("orders", { partner_id: item.dataset.customer });
    });

    document.getElementById("bdLowStock").addEventListener("click", function (event) {
        var row = event.target.closest("[data-stock]");
        if (row) openDetails("stock", { key: row.dataset.stock });
    });

    document.getElementById("bdModalClose").addEventListener("click", closeModal);
    document.getElementById("bdModalBackdrop").addEventListener("click", closeModal);
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") closeModal();
    });

    function load() {
        var errorEl = document.getElementById("bdError");
        errorEl.style.display = "none";
        var url = dataUrl + "?start=" + encodeURIComponent(startInput.value) +
            "&end=" + encodeURIComponent(endInput.value);
        fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
            .then(function (response) {
                if (!response.ok) throw new Error("HTTP " + response.status);
                return response.json();
            })
            .then(function (data) {
                if (!data.ok) throw new Error(data.error || "Could not load dashboard");
                render(data);
            })
            .catch(function (error) {
                errorEl.textContent = "Could not load dashboard data: " + error.message;
                errorEl.style.display = "";
            });
    }

    load();
})();
