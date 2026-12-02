(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");

  const id = parseInt(ui.params().get("order"), 10);
  const root = $("#root");
  let order = null;

  const METHODS = [["UPI", "UPI", "Pay with any UPI app"], ["CARD", "Card", "Credit or debit card"], ["WALLET", "Wallet", "Campus or mobile wallet"]];

  function resultPanel(kind, title, text, actions) {
    root.innerHTML = '<div class="panel container--narrow"><div class="banner banner--' + kind + '" role="status"><strong>' + ui.esc(title) + "</strong><br>" + ui.esc(text) + '</div><div class="action-bar">' + actions + "</div></div>";
  }

  function render() {
    $(".page-head h1").textContent = "Pay for " + order.order_number;
    const canPay = order.actions.includes("pay");
    if (!canPay) {
      const paid = order.payment_status === "SUCCESS";
      return resultPanel(paid ? "ok" : "info", paid ? "This order is paid" : "This order can't be paid", paid ? "It has been sent to " + order.restaurant_name + "." : "Its status is " + ui.statusLabel(order.status) + ".",
        '<a class="btn btn--primary" href="order.html?id=' + order.id + '">View order</a>');
    }
    root.innerHTML = '<div class="cart-layout"><form class="panel" id="pay-form" novalidate>' +
      '<div class="testmode" role="note"><strong>Test mode.</strong> This is a simulated payment: no real money moves and no card details are collected.</div>' +
      (order.payment_status === "FAILED" ? '<div class="banner banner--bad" role="alert">Your last payment attempt failed. You can try again.</div>' : "") +
      '<p class="form-error" role="alert"></p><fieldset class="field fieldset-plain"><legend class="label">Payment method</legend><div class="choices">' +
      METHODS.map(([v, l, d], i) => '<label class="choice"><input type="radio" name="method" value="' + v + '"' + (i === 0 ? " checked" : "") + '><div class="grow"><strong>' + l + "</strong><small>" + d + "</small></div></label>").join("") + "</div></fieldset>" +
      '<fieldset class="field fieldset-plain"><legend class="label">Simulate the bank\'s response</legend><div class="choices">' +
      '<label class="choice"><input type="radio" name="outcome" value="SUCCESS" checked><div class="grow"><strong>Payment succeeds</strong></div></label>' +
      '<label class="choice"><input type="radio" name="outcome" value="FAILURE"><div class="grow"><strong>Payment fails</strong><small>See how a declined payment is handled</small></div></label></div></fieldset>' +
      '<button class="btn btn--primary btn--block" type="submit">Pay ' + ui.money(order.total_amount) + "</button></form>" +
      '<aside class="panel summary"><h2>Order summary</h2><p class="muted">' + ui.esc(order.restaurant_name) + "</p><table class=\"item-table\"><tbody>" +
      order.items.map((i) => "<tr><td>" + i.quantity + "× " + ui.esc(i.item_name) + "</td><td>" + ui.money(i.line_total) + "</td></tr>").join("") + "</tbody></table>" +
      '<dl><dt>Subtotal</dt><dd>' + ui.money(order.subtotal) + "</dd><dt>Delivery</dt><dd>" + (order.delivery_fee ? ui.money(order.delivery_fee) : "Free") + "</dd><dt>Taxes (GST)</dt><dd>" + ui.money(order.tax_amount) + "</dd></dl>" +
      '<dl><dt class="total">Total</dt><dd class="total">' + ui.money(order.total_amount) + "</dd></dl></aside></div>";

    const form = $("#pay-form");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("button[type=submit]", form); ui.setBusy(btn, true, "Processing payment");
      try {
        const res = await api.post("/payments/orders/" + order.id + "/pay", { method: form.elements.method.value, outcome: form.elements.outcome.value });
        if (res.payment_status === "SUCCESS") {
          resultPanel("ok", "Payment successful", res.message + " Reference: " + res.payment.transaction_ref,
            '<a class="btn btn--primary" href="order.html?id=' + order.id + '">Track your order</a><a class="btn btn--ghost" href="restaurants.html">Keep browsing</a>');
        } else {
          resultPanel("bad", "Payment failed", res.message,
            '<button type="button" class="btn btn--primary" id="retry">Try again</button><button type="button" class="btn btn--danger-outline" id="cancel">Cancel order</button><a class="btn btn--ghost" href="order.html?id=' + order.id + '">View order</a>');
          // handlers are attached synchronously (a fast click must never be lost); fresh data is fetched inside them
          $("#retry").addEventListener("click", async () => { try { order = await api.get("/orders/" + order.id); render(); } catch (e2) { ui.toast(ui.apiMessage(e2), "error"); } });
          $("#cancel").addEventListener("click", async () => {
            if (!(await ui.confirm({ title: "Cancel this order?", message: "You haven't been charged.", confirmLabel: "Cancel order", danger: true }))) return;
            try { await api.post("/orders/" + order.id + "/cancel", {}); location.href = "order.html?id=" + order.id; } catch (err) { ui.toast(ui.apiMessage(err), "error"); }
          });
        }
      } catch (err) { ui.setBusy(btn, false); ui.showFormError(form, err); }
    });
  }

  (async function init() {
    if (!id) { root.innerHTML = ui.emptyState("🧾", "No order selected", "Open an order from your order list.", '<a class="btn btn--dark" href="orders.html">My orders</a>'); return; }
    root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
    try { order = await api.get("/orders/" + id); render(); }
    catch (e) { root.innerHTML = ui.emptyState("🧾", e.status === 404 ? "Order not found" : "Couldn't load the order", ui.apiMessage(e), '<a class="btn btn--dark" href="orders.html">My orders</a>'); }
  })();
})();
