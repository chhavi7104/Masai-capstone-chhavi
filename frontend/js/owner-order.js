(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner-orders");

  const id = parseInt(ui.params().get("id"), 10);
  const root = $("#root");
  let order = null;

  function render() {
    const o = order;
    $(".page-head h1").textContent = "Order " + o.order_number;
    $(".page-head p").innerHTML = '<a href="owner-orders.html">&larr; All orders</a> &nbsp; ' + ui.statusBadge(o.status) + " &nbsp;Placed " + ui.fmtDateTime(o.created_at) + " &middot; " + ui.esc(o.restaurant_name);
    const events = o.history.map((h) => "<li><strong>" + (h.from_status === h.to_status ? "Update" : ui.statusLabel(h.to_status)) + "</strong> &middot; " + ui.fmtDateTime(h.created_at) + (h.actor_role ? " &middot; " + h.actor_role.toLowerCase() : "") + (h.note ? "<br>" + ui.esc(h.note) : "") + "</li>").join("");
    const partner = o.delivery_partner;
    const r = o.refund;
    const ops = CB.ops.buttons(o.actions).replace("Assign delivery partner", partner ? "Reassign delivery partner" : "Assign delivery partner");
    root.innerHTML = '<div class="detail-grid"><div class="stack">' +
      (o.status === "PENDING" ? '<div class="banner banner--wait" role="status"><strong>New order.</strong> Accept it to start preparing, or reject it with a reason.</div>' : "") +
      (o.status === "REFUND_REQUESTED" ? '<div class="banner banner--wait" role="status"><strong>The customer asked for a refund.</strong> Review the request below.</div>' : "") +
      (ops ? '<section class="panel"><h2>Actions</h2><div class="action-bar">' + ops + "</div></section>" : "") +
      '<section class="panel"><h2>Items</h2><table class="item-table"><tbody>' + o.items.map((i) => "<tr><td>" + i.quantity + "× " + ui.esc(i.item_name) + "</td><td>" + ui.money(i.line_total) + "</td></tr>").join("") + "</tbody></table>" +
      (o.notes ? '<p class="banner banner--info"><strong>Customer notes:</strong> ' + ui.esc(o.notes) + "</p>" : "") + "</section>" +
      (r ? '<section class="panel"><h2>Refund request</h2><dl class="kv-list"><dt>Status</dt><dd>' + ui.esc(r.status) + "</dd><dt>Customer's reason</dt><dd>" + ui.esc(r.reason) + "</dd>" + (r.rejection_reason ? "<dt>Your reply</dt><dd>" + ui.esc(r.rejection_reason) + "</dd>" : "") + "<dt>Amount</dt><dd>" + ui.money(r.amount) + "</dd></dl></section>" : "") +
      (o.review ? '<section class="panel"><h2>Customer review</h2><p>' + ui.stars(o.review.rating) + "</p>" + (o.review.comment ? "<p>" + ui.esc(o.review.comment) + "</p>" : "") + "</section>" : "") +
      '<section class="panel"><h2>History</h2><ul class="events">' + events + "</ul></section></div>" +
      '<aside class="stack"><section class="panel summary"><h2>Payment</h2><dl><dt>Subtotal</dt><dd>' + ui.money(o.subtotal) + "</dd><dt>Delivery</dt><dd>" + ui.money(o.delivery_fee) + "</dd><dt>Taxes</dt><dd>" + ui.money(o.tax_amount) + "</dd></dl>" +
      '<dl><dt class="total">Total</dt><dd class="total">' + ui.money(o.total_amount) + '</dd></dl><p class="muted">' + ui.esc(ui.PAYMENT[o.payment_status]) + (o.payment_method ? " via " + ui.esc(o.payment_method) : "") + "</p></section>" +
      '<section class="panel"><h2>Customer &amp; delivery</h2><dl class="kv-list"><dt>Customer</dt><dd>' + ui.esc(o.customer_name) + "</dd><dt>Deliver to</dt><dd>" + ui.esc(o.delivery_name) + " &middot; " + ui.esc(o.delivery_phone) + "<br>" + ui.esc(o.delivery_address) + "</dd>" +
      (o.delivery_landmark ? "<dt>Landmark</dt><dd>" + ui.esc(o.delivery_landmark) + "</dd>" : "") +
      "<dt>Delivery partner</dt><dd>" + (partner ? ui.esc(partner.full_name) + (o.delivery_accepted ? " (accepted)" : " (waiting to accept)") + (partner.phone ? "<br>" + ui.esc(partner.phone) : "") : "Not assigned") + "</dd></dl></section></aside></div>";
  }

  root.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    ui.setBusy(b, true);
    const changed = await CB.ops.perform(b.dataset.op, order);
    if (changed) load(); else ui.setBusy(b, false);
  });

  async function load(initial) {
    try { order = await api.get("/orders/" + id); render(); }
    catch (e) { if (initial) root.innerHTML = ui.emptyState("🧾", e.status === 404 ? "Order not found" : "Couldn't load this order", e.status === 404 ? "It may belong to another restaurant, or hasn't been paid yet." : ui.apiMessage(e), '<a class="btn btn--dark" href="owner-orders.html">All orders</a>'); }
  }
  if (!id) { root.innerHTML = ui.emptyState("🧾", "No order selected", "Open an order from your orders list.", '<a class="btn btn--dark" href="owner-orders.html">All orders</a>'); return; }
  root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
  load(true);
  ui.poll(() => { if (order && !document.querySelector(".modal-backdrop")) load(); }, 20000);
})();
