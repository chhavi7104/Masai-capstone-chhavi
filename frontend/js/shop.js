/* Cart + notification badges, and the "Add to cart" behaviour shared by every dish card. */
(function () {
  const CB = (window.CB = window.CB || {});
  const $ = (s) => document.querySelector(s);

  function setBadge(id, n) {
    const el = $("#" + id);
    if (!el) return;
    el.textContent = n > 99 ? "99+" : String(n);
    el.hidden = !(n > 0);
  }

  async function refreshBadges() {
    const user = CB.auth.getUser();
    if (!user) return;
    if (user.role === "CUSTOMER") {
      try { setBadge("cart-count", (await CB.api.get("/cart")).item_count); } catch (e) { /* badge is best-effort */ }
    }
    try { setBadge("bell-count", (await CB.api.get("/notifications/unread-count")).unread); } catch (e) { /* ignore */ }
  }

  let timer = null;
  function startPolling() {
    if (timer || !CB.auth.getUser()) return;
    timer = setInterval(() => { if (!document.hidden) refreshBadges(); }, 30000);
  }

  async function addToCart(itemId, btn) {
    const user = CB.auth.getUser();
    if (!user) {
      location.href = "login.html?next=" + encodeURIComponent(location.pathname.split("/").pop() + location.search);
      return;
    }
    if (user.role !== "CUSTOMER") return CB.ui.toast("Only customers can order food.", "error");
    CB.ui.setBusy(btn, true);
    try {
      let cart;
      try {
        cart = await CB.api.post("/cart/items", { menu_item_id: itemId, quantity: 1 });
      } catch (e) {
        if (e.code !== "cart_restaurant_conflict") throw e;
        const d = e.details || {};
        const ok = await CB.ui.confirm({
          title: "Start a new cart?",
          message: "Your cart has items from " + (d.current_restaurant_name || "another restaurant") + ". You can only order from one restaurant at a time, so adding this will clear your current cart.",
          confirmLabel: "Start new cart",
        });
        if (!ok) return;
        cart = await CB.api.post("/cart/items", { menu_item_id: itemId, quantity: 1, replace_cart: true });
      }
      setBadge("cart-count", cart.item_count);
      const line = cart.items.find((l) => l.menu_item_id === itemId);
      CB.ui.toast("Added " + (line ? line.name : "item") + " to your cart (" + cart.item_count + " in cart)", "success");
    } catch (e) {
      CB.ui.toast(CB.ui.apiMessage(e), "error");
    } finally {
      CB.ui.setBusy(btn, false);
    }
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-add]");
    if (b) { e.preventDefault(); addToCart(Number(b.dataset.add), b); }
  });

  CB.shop = { refreshBadges, setBadge, startPolling, addToCart };
})();
