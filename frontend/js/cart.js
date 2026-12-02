(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("cart");

  const root = $("#root");
  let cart = null, busy = false;

  const lineHtml = (l) =>
    '<div class="cart-line' + (l.issues.length ? " has-issue" : "") + '" data-id="' + l.menu_item_id + '"><div class="thumb">' + ui.mediaHtml(l.image_url, l.name) + "</div>" +
    '<div><h3><span class="diet ' + (l.is_vegetarian ? "diet--veg" : "diet--nonveg") + '" role="img" aria-label="' + (l.is_vegetarian ? "Vegetarian" : "Non-vegetarian") + '"></span> ' + ui.esc(l.name) + "</h3>" +
    '<span class="muted">' + ui.money(l.unit_price) + " each</span>" + (l.issues.length ? '<p class="form-error">Currently unavailable</p>' : "") + "</div>" +
    '<div class="line-right"><strong>' + ui.money(l.line_total) + '</strong><div class="row">' +
    '<div class="stepper" role="group" aria-label="Quantity of ' + ui.esc(l.name) + '"><button type="button" data-delta="-1" aria-label="Decrease quantity">&minus;</button><output aria-live="polite">' + l.quantity + '</output><button type="button" data-delta="1" aria-label="Increase quantity"' + (l.is_available ? "" : " disabled") + '>+</button></div>' +
    '<button type="button" class="link-btn" data-remove>Remove</button></div></div></div>';

  function render() {
    $(".page-head p").textContent = cart.item_count ? cart.item_count + (cart.item_count === 1 ? " item" : " items") + " from " + cart.restaurant.name : "Review your items, then check out.";
    if (!cart.items.length) {
      root.innerHTML = ui.emptyState("🛒", "Your cart is empty", "Find something tasty and add it here.", '<a class="btn btn--primary" href="restaurants.html">Browse restaurants</a>');
      return;
    }
    const toFree = cart.delivery_fee > 0 ? cart.free_delivery_above - cart.subtotal : 0;
    root.innerHTML = '<div class="cart-layout"><section class="panel">' +
      (cart.issues.length ? '<div class="warn" role="alert">Fix these before checking out:<ul>' + cart.issues.map((i) => "<li>" + ui.esc(i) + "</li>").join("") + "</ul></div>" : "") +
      '<div class="row row--between"><h2>' + ui.esc(cart.restaurant.name) + "</h2>" + '<a class="btn btn--ghost btn--sm" href="restaurant.html?id=' + cart.restaurant.id + '">Add more items</a></div>' +
      cart.items.map(lineHtml).join("") + "</section>" +
      '<aside class="panel summary"><h2>Order summary</h2><dl><dt>Subtotal</dt><dd>' + ui.money(cart.subtotal) + "</dd><dt>Delivery</dt><dd>" + (cart.delivery_fee ? ui.money(cart.delivery_fee) : "Free") + "</dd><dt>Taxes (GST)</dt><dd>" + ui.money(cart.tax_amount) + "</dd></dl>" +
      '<dl><dt class="total">Total</dt><dd class="total">' + ui.money(cart.total_amount) + "</dd></dl>" +
      (toFree > 0 ? '<p class="muted">Add ' + ui.money(toFree) + " more for free delivery.</p>" : '<p class="muted">You get free delivery on this order.</p>') +
      (cart.can_checkout ? '<a class="btn btn--primary btn--block" href="checkout.html">Proceed to checkout</a>' : '<button type="button" class="btn btn--primary btn--block" disabled>Proceed to checkout</button>') +
      '<p><button type="button" class="link-btn" data-clear>Clear cart</button></p></aside></div>';
  }

  async function mutate(fn) {
    if (busy) return;
    busy = true; root.setAttribute("aria-busy", "true");
    try { cart = await fn(); render(); CB.shop.setBadge("cart-count", cart.item_count); }
    catch (e) { ui.toast(ui.apiMessage(e), "error"); if (e.status === 404) load(); }
    finally { busy = false; root.removeAttribute("aria-busy"); }
  }

  root.addEventListener("click", async (e) => {
    const line = e.target.closest("[data-id]"); const id = line && Number(line.dataset.id);
    const d = e.target.closest("[data-delta]");
    if (d) return mutate(() => api.patch("/cart/items/" + id, { delta: Number(d.dataset.delta) }));
    if (e.target.closest("[data-remove]")) return mutate(() => api.del("/cart/items/" + id));
    if (e.target.closest("[data-clear]")) {
      if (await ui.confirm({ title: "Clear your cart?", message: "All items will be removed.", confirmLabel: "Clear cart", danger: true })) mutate(() => api.del("/cart"));
    }
  });

  async function load() {
    root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
    try { cart = await api.get("/cart"); render(); CB.shop.setBadge("cart-count", cart.item_count); }
    catch (e) { root.innerHTML = ui.emptyState("😕", "Couldn't load your cart", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }
  load();
})();
