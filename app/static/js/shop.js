(() => {
    "use strict";

    async function getJSON(url) {
        const r = await fetch(url, { credentials: "same-origin" });
        return r.json();
    }

    async function postJSON(url, body) {
        const r = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify(body || {})
        });
        return r.json();
    }

    function money(n) {
        const v = Number(n || 0);
        return `$${v.toFixed(2)}`;
    }

    async function refreshBadges() {
        const bag = document.getElementById("bagCount");
        const wish = document.getElementById("wishCount");

        try {
            if (bag) {
                const s = await getJSON("/api/cart/summary");
                if (s && s.success) bag.textContent = String(s.items_count || 0);
            }
            if (wish) {
                const w = await getJSON("/api/wishlist/summary");
                if (w && w.success) wish.textContent = String(w.count || 0);
            }
        } catch (e) {
            // silent
        }
    }

    async function initCatalogButtons() {
        const addBtns = document.querySelectorAll("[data-cart-add]");
        const wishBtns = document.querySelectorAll("[data-wishlist-toggle]");
        if (!addBtns.length && !wishBtns.length) return;

        // mark existing wishlist items
        try {
            const wl = await getJSON("/api/wishlist");
            const ids = new Set((wl && wl.success && wl.ids) ? wl.ids : []);
            wishBtns.forEach(btn => {
                const id = Number(btn.getAttribute("data-wishlist-toggle"));
                if (ids.has(id)) {
                    btn.classList.add("is-active");
                    btn.textContent = "♥";
                }
            });
        } catch { }

        addBtns.forEach(btn => {
            btn.addEventListener("click", async () => {
                const id = Number(btn.getAttribute("data-cart-add"));
                btn.disabled = true;
                const old = btn.textContent;
                btn.textContent = "Adding...";
                try {
                    const res = await postJSON("/api/cart/add", { product_id: id, qty: 1 });
                    if (!res.success) alert(res.error || "Failed to add to cart");
                    await refreshBadges();
                } finally {
                    btn.disabled = false;
                    btn.textContent = old;
                }
            });
        });

        wishBtns.forEach(btn => {
            btn.addEventListener("click", async () => {
                const id = Number(btn.getAttribute("data-wishlist-toggle"));
                const res = await postJSON("/api/wishlist/toggle", { product_id: id });
                if (!res.success) return alert(res.error || "Wishlist failed");

                const active = !!res.in_wishlist;
                btn.classList.toggle("is-active", active);
                btn.textContent = active ? "♥" : "♡";
                await refreshBadges();
            });
        });
    }

    async function renderCart() {
        const root = document.getElementById("cartView");
        if (!root) return;

        const totalEl = document.getElementById("cartTotal");
        const data = await getJSON("/api/cart");
        if (!data.success) {
            root.innerHTML = `<p class="sr-muted">${data.error || "Unable to load cart."}</p>`;
            return;
        }

        if (!data.items || data.items.length === 0) {
            root.innerHTML = `<p class="sr-muted">Your bag is empty.</p>`;
            if (totalEl) totalEl.textContent = "$0.00";
            return;
        }

        root.innerHTML = data.items.map(it => `
      <div class="sr-cart__item">
        <img class="sr-cart__img" src="${it.image_url || "/static/img/product-placeholder.jpg"}" alt="${it.name}">
        <div class="sr-cart__info">
          <div class="sr-cart__top">
            <strong>${it.name}</strong>
            <span class="sr-muted">${money(it.subtotal)}</span>
          </div>
          <div class="sr-cart__meta sr-muted">${(it.category || "").toString()}</div>

          <div class="sr-cart__controls">
            <button class="sr-btn sr-btn--mini" data-dec="${it.product_id}">-</button>
            <span class="sr-cart__qty">${it.quantity}</span>
            <button class="sr-btn sr-btn--mini" data-inc="${it.product_id}">+</button>
            <button class="sr-btn" data-rm="${it.product_id}">Remove</button>
          </div>
        </div>
      </div>
    `).join("");

        if (totalEl) totalEl.textContent = money(data.total);

        // bind controls
        root.querySelectorAll("[data-inc]").forEach(b => b.addEventListener("click", async () => {
            const pid = Number(b.getAttribute("data-inc"));
            const item = data.items.find(x => Number(x.product_id) === pid);
            await postJSON("/api/cart/update", { product_id: pid, qty: Number(item.quantity) + 1 });
            await refreshBadges();
            await renderCart();
        }));

        root.querySelectorAll("[data-dec]").forEach(b => b.addEventListener("click", async () => {
            const pid = Number(b.getAttribute("data-dec"));
            const item = data.items.find(x => Number(x.product_id) === pid);
            await postJSON("/api/cart/update", { product_id: pid, qty: Number(item.quantity) - 1 });
            await refreshBadges();
            await renderCart();
        }));

        root.querySelectorAll("[data-rm]").forEach(b => b.addEventListener("click", async () => {
            const pid = Number(b.getAttribute("data-rm"));
            await postJSON("/api/cart/remove", { product_id: pid });
            await refreshBadges();
            await renderCart();
        }));
    }

    async function initCheckout() {
        const btn = document.getElementById("checkoutBtn");
        if (!btn) return;

        btn.addEventListener("click", async () => {
            btn.disabled = true;
            const old = btn.textContent;
            btn.textContent = "Processing...";
            try {
                const res = await postJSON("/api/checkout", {});
                if (!res.success) return alert(res.error || "Checkout failed");
                await refreshBadges();
                window.location.href = `/order-success/${encodeURIComponent(res.order_id)}`;
            } finally {
                btn.disabled = false;
                btn.textContent = old;
            }
        });
    }

    async function renderWishlist() {
        const root = document.getElementById("wishlistView");
        if (!root) return;

        const data = await getJSON("/api/wishlist");
        if (!data.success) {
            root.innerHTML = `<p class="sr-muted">${data.error || "Unable to load wishlist."}</p>`;
            return;
        }

        if (!data.items || data.items.length === 0) {
            root.innerHTML = `<p class="sr-muted">No saved picks yet.</p>`;
            return;
        }

        root.innerHTML = data.items.map(p => `
      <article class="sr-card" style="overflow:hidden">
        <div class="sr-card__media">
          <img src="${p.image_url || "/static/img/product-placeholder.jpg"}" alt="${p.name}" loading="lazy">
        </div>
        <div class="sr-card__body">
          <div>
            <h3 class="sr-card__title">${p.name}</h3>
            <p class="sr-card__meta">${p.category || ""}</p>
          </div>
          <div class="sr-card__row">
            <span class="sr-price">${money(p.price)}</span>
            <div class="sr-card__actions">
              <button class="sr-btn sr-btn--mini" data-cart-add="${p.product_id}">Add to bag</button>
              <button class="sr-wishbtn is-active" data-wishlist-toggle="${p.product_id}">♥</button>
            </div>
          </div>
        </div>
      </article>
    `).join("");

        // reuse catalog handlers
        await initCatalogButtons();
    }

    document.addEventListener("DOMContentLoaded", async () => {
        await refreshBadges();
        await initCatalogButtons();
        await renderCart();
        await initCheckout();
        await renderWishlist();
    });
})();