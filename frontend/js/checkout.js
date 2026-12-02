(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("cart");

  const root = $("#root");
  let cart = null, addressId = null, placing = false;

  function summaryHtml() {
    return '<aside class="panel summary"><h2>Order summary</h2><p class="muted">' + ui.esc(cart.restaurant.name) + "</p>" +
      '<table class="item-table"><tbody>' + cart.items.map((l) => "<tr><td>" + l.quantity + "× " + ui.esc(l.name) + "</td><td>" + ui.money(l.line_total) + "</td></tr>").join("") + "</tbody></table>" +
      '<dl><dt>Subtotal</dt><dd>' + ui.money(cart.subtotal) + "</dd><dt>Delivery</dt><dd>" + (cart.delivery_fee ? ui.money(cart.delivery_fee) : "Free") + "</dd><dt>Taxes (GST)</dt><dd>" + ui.money(cart.tax_amount) + "</dd></dl>" +
      '<dl><dt class="total">Total</dt><dd class="total">' + ui.money(cart.total_amount) + "</dd></dl>" +
      '<button type="button" class="btn btn--primary btn--block" id="place" disabled>Place order</button>' +
      '<p class="hint muted">You\'ll pay on the next step. Your order is sent to the restaurant after payment.</p></aside>';
  }

  function refreshButton() { const b = $("#place"); if (b) b.disabled = placing || !addressId; }

  async function init() {
    root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
    try { cart = await api.get("/cart"); }
    catch (e) { root.innerHTML = ui.emptyState("😕", "Couldn't load your cart", ui.apiMessage(e)); return; }
    if (!cart.items.length) { location.replace("cart.html"); return; }
    if (!cart.can_checkout) { sessionStorage.setItem("campusbite.flash", JSON.stringify({ type: "error", msg: cart.issues[0] || "Your cart needs attention before checkout." })); location.replace("cart.html"); return; }

    root.innerHTML = '<div class="cart-layout"><div class="stack"><section class="panel"><h2>Delivery address</h2><div id="addr-box"></div></section>' +
      '<section class="panel"><h2>Notes for the restaurant</h2><div class="field"><label class="sr-only" for="notes">Notes</label><textarea class="textarea" id="notes" maxlength="300" placeholder="Allergies, spice level, how to find you… (optional)"></textarea></div></section></div>' + summaryHtml() + "</div>";
    CB.addr.mount($("#addr-box"), { selectable: true, onChange: (id) => { addressId = id; refreshButton(); } });

    $("#place").addEventListener("click", async () => {
      if (placing || !addressId) return;
      placing = true; const btn = $("#place"); ui.setBusy(btn, true, "Placing order");
      try {
        const order = await api.post("/orders", { address_id: addressId, notes: $("#notes").value.trim() || null, expected_total: cart.total_amount });
        CB.shop.setBadge("cart-count", 0);
        location.href = "payment.html?order=" + order.id;
      } catch (e) {
        placing = false; ui.setBusy(btn, false); refreshButton();
        if (e.code === "price_changed") { ui.toast("Prices changed while you were checking out. Please review your updated total.", "error"); init(); }
        else if (e.code === "item_unavailable" || e.code === "conflict" || (e.status === 400 && /empty/.test(e.message))) { ui.toast(e.message, "error"); setTimeout(() => (location.href = "cart.html"), 1500); }
        else ui.toast(ui.apiMessage(e), "error");
      }
    });
  }
  init();
})();
