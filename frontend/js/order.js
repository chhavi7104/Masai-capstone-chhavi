(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");

  const id = parseInt(ui.params().get("id"), 10);
  const root = $("#root");
  const STEPS = [["PENDING", "Order placed"], ["ACCEPTED", "Accepted by restaurant"], ["PREPARING", "Being prepared"], ["READY_FOR_PICKUP", "Ready for pickup"], ["OUT_FOR_DELIVERY", "Out for delivery"], ["DELIVERED", "Delivered"]];
  const TERMINAL = ["DELIVERED", "REJECTED", "CANCELLED", "REFUNDED"];
  let order = null, stopPolling = null;

  function timeline(o) {
    const at = {};
    o.history.forEach((h) => { if (h.from_status !== h.to_status && !(h.to_status in at)) at[h.to_status] = h.created_at; });
    const reached = STEPS.filter(([s]) => s in at).map(([s]) => s);
    const lastIdx = STEPS.findIndex(([s]) => s === reached[reached.length - 1]);
    const finished = ["DELIVERED", "REFUND_REQUESTED", "REFUNDED"].includes(o.status);
    return '<ol class="track">' + STEPS.map(([s, label], i) => {
      const isDone = s in at && (i < lastIdx || finished || ["REJECTED", "CANCELLED"].includes(o.status));
      const isCurrent = !isDone && i === lastIdx && !["REJECTED", "CANCELLED"].includes(o.status);
      let sub = at[s] ? ui.fmtDateTime(at[s]) : "";
      if (s === "PENDING" && o.payment_status !== "SUCCESS" && o.status === "PENDING") sub = o.payment_status === "FAILED" ? "Payment failed. Try again to send it to the restaurant." : "Waiting for your payment";
      if (s === "PENDING" && o.status === "PENDING" && o.payment_status === "SUCCESS") sub += " &middot; waiting for the restaurant to accept";
      return '<li class="' + (isDone ? "done" : isCurrent ? "current" : "") + '"' + (isCurrent ? ' aria-current="step"' : "") + "><strong>" + label + "</strong><small>" + sub + "</small></li>";
    }).join("") + "</ol>";
  }

  function banner(o) {
    if (o.status === "REJECTED") return '<div class="banner banner--bad" role="status"><strong>The restaurant rejected this order.</strong><br>' + ui.esc(o.rejection_reason || "") + (o.payment_status === "REFUNDED" ? "<br>Your payment has been refunded." : "") + "</div>";
    if (o.status === "CANCELLED") return '<div class="banner banner--bad" role="status"><strong>This order was cancelled.</strong>' + (o.cancellation_reason ? "<br>" + ui.esc(o.cancellation_reason) : "") + (o.payment_status === "REFUNDED" ? "<br>Your payment has been refunded." : "") + "</div>";
    if (o.status === "REFUND_REQUESTED") return '<div class="banner banner--wait" role="status"><strong>Refund requested.</strong> The restaurant is reviewing your request.</div>';
    if (o.status === "REFUNDED") return '<div class="banner banner--ok" role="status"><strong>Refund approved.</strong> ' + ui.money(o.total_amount) + " has been returned to your payment method.</div>";
    return "";
  }

  const updates = (o) => {
    const rows = o.history.filter((h) => h.from_status === h.to_status || (h.note && !["PENDING"].includes(h.to_status)));
    return rows.length ? '<h3>Updates</h3><ul class="events">' + rows.map((h) => "<li>" + ui.fmtDateTime(h.created_at) + " &middot; " + ui.esc(h.note || "") + "</li>").join("") + "</ul>" : "";
  };

  function reviewPanel(o) {
    if (o.review) return '<section class="panel"><h2>Your review</h2><p>' + ui.stars(o.review.rating) + "</p>" + (o.review.comment ? "<p>" + ui.esc(o.review.comment) + "</p>" : '<p class="muted">No comment.</p>') + "</section>";
    if (!o.actions.includes("review")) return "";
    return '<section class="panel"><h2>How was it?</h2><form id="review-form" novalidate><p class="form-error" role="alert"></p>' +
      '<div class="field"><span class="label" id="rl">Your rating</span><div class="star-input" role="radiogroup" aria-labelledby="rl">' +
      [5, 4, 3, 2, 1].map((n) => '<input type="radio" id="star' + n + '" name="rating" value="' + n + '"><label for="star' + n + '" title="' + n + ' star' + (n > 1 ? "s" : "") + '"><span class="sr-only">' + n + " star" + (n > 1 ? "s" : "") + "</span>★</label>").join("") + "</div></div>" +
      '<div class="field"><label for="comment">Comment <span class="muted">(optional)</span></label><textarea class="textarea" id="comment" name="comment" maxlength="1000" placeholder="What did you like or not like?"></textarea></div>' +
      '<button class="btn btn--primary" type="submit">Submit review</button></form></section>';
  }

  function refundPanel(o) {
    if (!o.refund) return "";
    const r = o.refund, kind = r.status === "APPROVED" ? "ok" : r.status === "REJECTED" ? "bad" : "wait";
    return '<section class="panel"><h2>Refund</h2><div class="banner banner--' + kind + '"><strong>' + { REQUESTED: "Waiting for the restaurant", APPROVED: "Approved", REJECTED: "Rejected" }[r.status] + "</strong></div>" +
      '<dl class="kv-list"><dt>Your reason</dt><dd>' + ui.esc(r.reason) + "</dd>" + (r.rejection_reason ? "<dt>Restaurant's reply</dt><dd>" + ui.esc(r.rejection_reason) + "</dd>" : "") + "<dt>Amount</dt><dd>" + ui.money(r.amount) + "</dd></dl></section>";
  }

  function render() {
    const o = order;
    $(".page-head h1").textContent = "Order " + o.order_number;
    $(".page-head p").innerHTML = ui.statusBadge(o) + " &nbsp;Placed " + ui.fmtDateTime(o.created_at) + ' from <a href="restaurant.html?id=' + o.restaurant_id + '"><strong>' + ui.esc(o.restaurant_name) + "</strong></a>";
    const partner = o.delivery_partner;
    const acts = [];
    if (o.actions.includes("pay")) acts.push('<a class="btn btn--primary" href="payment.html?order=' + o.id + '">Pay ' + ui.money(o.total_amount) + "</a>");
    if (o.actions.includes("cancel")) acts.push('<button type="button" class="btn btn--danger-outline" data-act="cancel">Cancel order</button>');
    if (o.actions.includes("request_refund")) acts.push('<button type="button" class="btn btn--outline" data-act="refund">Request a refund</button>');
    root.innerHTML = '<div class="detail-grid"><div class="stack">' + banner(o) +
      '<section class="panel"><h2>Order status</h2>' + timeline(o) + updates(o) + "</section>" +
      '<section class="panel"><h2>Items</h2><table class="item-table"><tbody>' + o.items.map((i) => "<tr><td>" + i.quantity + "× " + ui.esc(i.item_name) + "</td><td>" + ui.money(i.line_total) + "</td></tr>").join("") + "</tbody></table></section>" +
      reviewPanel(o) + refundPanel(o) + '</div><aside class="stack"><section class="panel summary"><h2>Summary</h2><dl><dt>Subtotal</dt><dd>' + ui.money(o.subtotal) + "</dd><dt>Delivery</dt><dd>" + (o.delivery_fee ? ui.money(o.delivery_fee) : "Free") + "</dd><dt>Taxes (GST)</dt><dd>" + ui.money(o.tax_amount) + "</dd></dl>" +
      '<dl><dt class="total">Total</dt><dd class="total">' + ui.money(o.total_amount) + "</dd></dl>" +
      '<p class="muted">Payment: <strong>' + ui.esc(ui.PAYMENT[o.payment_status] || o.payment_status) + "</strong>" + (o.payment_method ? " via " + ui.esc(o.payment_method) : "") + "</p>" + (acts.length ? '<div class="action-bar">' + acts.join("") + "</div>" : "") + "</section>" +
      '<section class="panel"><h2>Delivery</h2><dl class="kv-list"><dt>Deliver to</dt><dd>' + ui.esc(o.delivery_name) + " &middot; " + ui.esc(o.delivery_phone) + "<br>" + ui.esc(o.delivery_address) + "</dd>" +
      (o.delivery_landmark ? "<dt>Landmark</dt><dd>" + ui.esc(o.delivery_landmark) + "</dd>" : "") + (o.notes ? "<dt>Your notes</dt><dd>" + ui.esc(o.notes) + "</dd>" : "") +
      "<dt>Delivery partner</dt><dd>" + (partner ? ui.esc(partner.full_name) + (partner.phone ? " &middot; " + ui.esc(partner.phone) : (o.delivery_accepted ? "" : " (not yet confirmed)")) : "Not assigned yet") + "</dd>" +
      "<dt>Restaurant</dt><dd>" + ui.esc(o.restaurant_name) + "<br>" + ui.esc(o.restaurant_address) + (o.restaurant_phone ? "<br>" + ui.esc(o.restaurant_phone) : "") + "</dd></dl></section></aside></div>";
    wire();
  }

  function wire() {
    const cancel = $('[data-act="cancel"]'), refund = $('[data-act="refund"]'), rf = $("#review-form");
    if (cancel) cancel.addEventListener("click", async () => {
      const reason = await ui.reasonDialog({ title: "Cancel this order?", intro: order.payment_status === "SUCCESS" ? "Your payment will be refunded." : "You haven't been charged.", label: "Reason (optional)", confirmLabel: "Cancel order", cancelLabel: "Keep order", danger: true });
      if (reason === null) return;
      try { order = await api.post("/orders/" + order.id + "/cancel", { reason: reason || null }); render(); ui.toast("Order cancelled", "success"); }
      catch (e) { ui.toast(ui.apiMessage(e), "error"); if (e.status === 409) load(); }
    });
    if (refund) refund.addEventListener("click", async () => {
      const reason = await ui.reasonDialog({ title: "Request a refund", intro: "Tell the restaurant what went wrong. They'll review your request.", label: "Reason", required: true, min: 5, requiredMessage: "Please describe the problem (at least 5 characters).", max: 500, confirmLabel: "Send request" });
      if (reason === null) return;
      try { await api.post("/refunds", { order_id: order.id, reason }); ui.toast("Refund requested", "success"); load(); }
      catch (e) { ui.toast(ui.apiMessage(e), "error"); }
    });
    if (rf) rf.addEventListener("submit", async (e) => {
      e.preventDefault(); ui.clearFormErrors(rf);
      const rating = rf.elements.rating.value;
      if (!rating) { $(".form-error", rf).textContent = "Choose a star rating."; return; }
      const btn = $("button[type=submit]", rf); ui.setBusy(btn, true, "Submitting");
      try { await api.post("/reviews", { order_id: order.id, rating: Number(rating), comment: rf.elements.comment.value.trim() || null }); ui.toast("Thanks for your review!", "success"); load(); }
      catch (err) { ui.setBusy(btn, false); ui.showFormError(rf, err); }
    });
  }

  async function load(initial) {
    try {
      order = await api.get("/orders/" + id);
      render();
      if (TERMINAL.includes(order.status) && stopPolling) { stopPolling(); stopPolling = null; }
    } catch (e) {
      if (initial) root.innerHTML = ui.emptyState("🧾", e.status === 404 ? "Order not found" : "Couldn't load this order", ui.apiMessage(e), '<a class="btn btn--dark" href="orders.html">My orders</a>');
    }
  }

  if (!id) { root.innerHTML = ui.emptyState("🧾", "No order selected", "Open an order from your order list.", '<a class="btn btn--dark" href="orders.html">My orders</a>'); return; }
  root.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
  load(true).then(() => { if (order && !TERMINAL.includes(order.status)) stopPolling = ui.poll(() => { if (!document.querySelector(".modal-backdrop")) load(); }, 15000); });
})();
