(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["DELIVERY_PARTNER"]);
  if (!user) return;
  ui.renderChrome("delivery");

  const id = parseInt(ui.params().get("id"), 10);
  const root = $("#root");
  let d = null;

  function render() {
    $(".page-head h1").textContent = "Delivery " + d.order_number;
    $(".page-head p").innerHTML = '<a href="delivery-dashboard.html">&larr; Dashboard</a> &nbsp; ' + ui.statusBadge(d.status) + (d.accepted ? " &nbsp;You accepted this delivery" : "");
    const ops = CB.ops.buttons(d.actions);
    const hint = d.actions.includes("accept_delivery") ? "Accept this delivery to confirm you'll pick it up."
      : d.actions.includes("pickup") ? "The food is ready. Pick it up and start the delivery."
      : d.accepted && ["ACCEPTED", "PREPARING"].includes(d.status) ? "Waiting for the restaurant to finish preparing the food." : d.actions.includes("deliver") ? "Hand the order over to the customer, then mark it delivered." : "";
    root.innerHTML = '<div class="detail-grid"><div class="stack">' + (hint ? '<div class="banner banner--info" role="status">' + hint + "</div>" : "") +
      (ops ? '<section class="panel"><h2>Actions</h2><div class="action-bar">' + ops + "</div></section>" : "") +
      '<section class="panel"><h2>1. Pickup</h2><dl class="kv-list"><dt>Restaurant</dt><dd>' + ui.esc(d.restaurant_name) + "</dd><dt>Address</dt><dd>" + ui.esc(d.restaurant_address) + "</dd>" + (d.restaurant_phone ? '<dt>Phone</dt><dd><a href="tel:' + ui.esc(d.restaurant_phone) + '">' + ui.esc(d.restaurant_phone) + "</a></dd>" : "") + "</dl></section>" +
      '<section class="panel"><h2>2. Drop-off</h2><dl class="kv-list"><dt>Customer</dt><dd>' + ui.esc(d.customer_name) + '</dd><dt>Phone</dt><dd><a href="tel:' + ui.esc(d.customer_phone) + '">' + ui.esc(d.customer_phone) + "</a></dd><dt>Address</dt><dd>" + ui.esc(d.customer_address) + "</dd>" +
      (d.landmark ? "<dt>Landmark</dt><dd>" + ui.esc(d.landmark) + "</dd>" : "") + (d.notes ? "<dt>Customer notes</dt><dd>" + ui.esc(d.notes) + "</dd>" : "") + "</dl></section></div>" +
      '<aside class="stack"><section class="panel summary"><h2>Order</h2><table class="item-table"><tbody>' + d.items.map((i) => "<tr><td>" + i.quantity + "× " + ui.esc(i.name) + "</td><td></td></tr>").join("") + "</tbody></table>" +
      '<dl><dt>Order total</dt><dd>' + ui.money(d.total_amount) + "</dd><dt>Payment</dt><dd>" + ui.esc(ui.PAYMENT[d.payment_status] || d.payment_status) + "</dd></dl>" +
      '<p class="muted">Assigned ' + ui.fmtDateTime(d.assigned_at) + (d.delivered_at ? "<br>Delivered " + ui.fmtDateTime(d.delivered_at) : "") + "</p></section></aside></div>";
  }

  root.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    ui.setBusy(b, true);
    const op = b.dataset.op;
    const changed = await CB.ops.perform(op, d);
    if (op === "decline_delivery" && changed) { location.href = "delivery-dashboard.html"; return; }
    if (changed) load(); else ui.setBusy(b, false);
  });

  async function load(initial) {
    try { d = await api.get("/deliveries/" + id); render(); }
    catch (e) { if (initial || e.status === 404) root.innerHTML = ui.emptyState("📦", e.status === 404 ? "Delivery not found" : "Couldn't load this delivery", e.status === 404 ? "It may have been reassigned to someone else." : ui.apiMessage(e), '<a class="btn btn--dark" href="delivery-dashboard.html">Dashboard</a>'); }
  }
  if (!id) { root.innerHTML = ui.emptyState("📦", "No delivery selected", "Open one from your dashboard.", '<a class="btn btn--dark" href="delivery-dashboard.html">Dashboard</a>'); return; }
  root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
  load(true);
  ui.poll(() => { if (d && !document.querySelector(".modal-backdrop")) load(); }, 20000);
})();
