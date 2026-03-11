(() => {
    "use strict";

    let chart = null;

    function readChartData() {
        const el = document.getElementById("stockChartData");
        if (!el) return null;

        try {
            const cfg = JSON.parse(el.textContent || "{}");
            return {
                labels: Array.isArray(cfg.labels) ? cfg.labels : [],
                values: Array.isArray(cfg.values) ? cfg.values : [],
                label: typeof cfg.label === "string" ? cfg.label : "Units"
            };
        } catch (e) {
            console.error("[dashboard] invalid JSON in #stockChartData", e);
            return null;
        }
    }

    function draw(type) {
        const canvas = document.getElementById("stockChart");
        if (!canvas) return console.error("[dashboard] #stockChart not found");
        if (!window.Chart) return console.error("[dashboard] Chart.js not loaded (check script order)");

        const data = readChartData();
        if (!data || data.labels.length === 0) {
            return console.error("[dashboard] chart data missing/empty");
        }

        if (chart) chart.destroy();

        chart = new Chart(canvas, {
            type,
            data: {
                labels: data.labels,
                datasets: [{
                    label: data.label,
                    data: data.values,
                    borderColor: "#212842",
                    backgroundColor: type === "bar"
                        ? "rgba(33,40,66,0.22)"
                        : "rgba(33,40,66,0.12)",
                    fill: type === "line",
                    tension: 0.35,
                    borderWidth: 2,
                    pointRadius: type === "line" ? 3 : 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: { y: { beginAtZero: true } }
            }
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        const select = document.getElementById("chartType");
        draw((select && select.value) ? select.value : "line");

        if (select) {
            select.addEventListener("change", () => draw(select.value));
        }
    });
})();