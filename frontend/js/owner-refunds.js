(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner-refunds");

  const KIND = { REQUESTED: ["wait", "Waiting for you"], APPROVED: ["done", "Approved"], REJECTED: ["bad", "Rejected"] };
  const state = { status: "REQUESTED", page: 1 };
  let items = [];

  async function load() {
    const list = $("#list"); list.innerHTML = ui.skeletons(2);
    try {
      const d = await api.get("/refunds", { status: state.status, page: state.page, page_size: 8 });
      items = d.items;
      list.innerHTML = d.items.length ? d.items.map((r) => '<article class="review-card" data-id="' + r.id + '"><header><h3><a href="owner-order.html?id=' + r.order_id + '">Order ' + ui.esc(r.order_number) + "</a> &middot; " + ui.esc(r.customer_name) +
        '</h3><span class="status status--' + KIND[r.status][0] + '">' + KIND[r.status][1] + "</span></header><p><strong>" + ui.money(r.amount) + "</strong> &middot; " + ui.esc(r.restaurant_name) + " &middot; requested " + ui.fmtDateTime(r.created_at) + "</p>" +
        "<p>&ldquo;" + ui.esc(r.reason) + "&rdquo;</p>" + (r.rejection_reason ? '<p class="banner banner--bad"><strong>Your reply:</strong> ' + ui.esc(r.rejection_reason) + "</p>" : "") +
        (r.status === "REQUESTED" ? '<div class="action-bar">' + CB.ops.buttons(["approve_refund", "reject_refund"], true) + "</div>" : "") + "</article>").join("")
        : ui.emptyState("💸", state.status === "REQUESTED" ? "Nothing waiting for a decision" : "No refund requests here", "Requests from customers appear here.");
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; load(); });
    } catch (e) { list.innerHTML = ui.emptyState("😕", "Couldn't load refunds", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }

  $("#list").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    const r = items.find((x) => x.id === Number(b.closest("[data-id]").dataset.id));
    ui.setBusy(b, true);
    const changed = await CB.ops.perform(b.dataset.op, { id: r.id });
    if (changed) load(); else ui.setBusy(b, false);
  });
  ui.$$("[data-status]").forEach((t) => t.addEventListener("click", () => {
    state.status = t.dataset.status; state.page = 1;
    ui.$$("[data-status]").forEach((x) => x.setAttribute("aria-selected", String(x === t)));
    load();
  }));
  load();
})();
