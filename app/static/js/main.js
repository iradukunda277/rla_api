/* =========================================================
   main.js (FIXED)
   - Theme toggle
   - Mobile menu
   - Catalog search/sort/filter
   - Admin table search
   - Scroll buttons
   ========================================================= */
(() => {
    "use strict";

    function initTheme() {
        const root = document.documentElement;
        const btn = document.getElementById("themeToggle") || document.getElementById("theme-toggle");
        const saved = localStorage.getItem("sr_theme");

        if (saved === "dark" || saved === "light") root.dataset.theme = saved;
        if (!root.dataset.theme) root.dataset.theme = "light";

        if (!btn) return;
        btn.addEventListener("click", () => {
            const next = (root.dataset.theme === "dark") ? "light" : "dark";
            root.dataset.theme = next;
            localStorage.setItem("sr_theme", next);
        });
    }

    function initMobileMenu() {
        const toggle = document.getElementById("menu-toggle");
        const nav = document.getElementById("main-nav");
        if (!toggle || !nav) return;

        toggle.addEventListener("click", () => nav.classList.toggle("open"));
    }

    function initScrollButtons() {
        document.querySelectorAll("[data-scroll-target]").forEach((btn) => {
            btn.addEventListener("click", () => {
                const target = btn.getAttribute("data-scroll-target");
                const el = document.querySelector(target);
                if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
            });
        });
    }

    function initCatalogControls() {
        const grid = document.getElementById("catalog-grid");
        if (!grid) return;

        const searchInput = document.getElementById("catalog-search");
        const sortSelect = document.getElementById("sort-price");
        const minInput = document.getElementById("min-price");
        const maxInput = document.getElementById("max-price");

        // IMPORTANT: your cards are .sr-card (not .product-card)
        const getCards = () => Array.from(grid.querySelectorAll(".sr-card"));

        function applyFilters() {
            const q = (searchInput?.value || "").trim().toLowerCase();
            const sort = sortSelect?.value || "default";
            const min = parseFloat(minInput?.value || "");
            const max = parseFloat(maxInput?.value || "");

            let cards = getCards();

            // filter
            cards.forEach((card) => {
                const name = (card.dataset.name || "").toLowerCase();
                const price = parseFloat(card.dataset.price || "0");

                const qOk = !q || name.includes(q);
                const minOk = Number.isNaN(min) || price >= min;
                const maxOk = Number.isNaN(max) || price <= max;

                card.style.display = (qOk && minOk && maxOk) ? "" : "none";
            });

            // sort visible
            cards = getCards().filter((c) => c.style.display !== "none");

            if (sort === "low-high") {
                cards.sort((a, b) => parseFloat(a.dataset.price) - parseFloat(b.dataset.price));
            } else if (sort === "high-low") {
                cards.sort((a, b) => parseFloat(b.dataset.price) - parseFloat(a.dataset.price));
            }

            cards.forEach((card) => grid.appendChild(card));
        }

        [searchInput, sortSelect, minInput, maxInput].forEach((el) => {
            if (!el) return;
            el.addEventListener("input", applyFilters);
            el.addEventListener("change", applyFilters);
        });
    }

    function initTableSearch() {
        const inputs = document.querySelectorAll("[data-table-search]");
        if (!inputs.length) return;

        inputs.forEach((input) => {
            input.addEventListener("input", () => {
                const tableSelector = input.getAttribute("data-table-search");
                const table = document.querySelector(tableSelector);
                if (!table) return;

                const term = input.value.trim().toLowerCase();
                const rows = table.querySelectorAll("tbody tr");

                rows.forEach((row) => {
                    row.style.display = row.innerText.toLowerCase().includes(term) ? "" : "none";
                });
            });
        });
    }

    document.addEventListener("DOMContentLoaded", () => {
        initTheme();
        initMobileMenu();
        initScrollButtons();
        initCatalogControls();
        initTableSearch();
    });
})();