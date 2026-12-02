(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");
  $("#subnav").innerHTML = ui.subnav("refunds", ui.CUSTOMER_SUBNAV);

  const root = $("#root");
  root.innerHTML = '<div class="stack" id="list"></div><nav class="pagination" id="pagination" aria-label="Pagination"></nav>';
  const KIND = { REQUESTED: ["wait", "Waiting for the restaurant"], APPROVED: ["done", "Approved and refunded"], REJECTED: ["bad", "Rejected"] };
  let page = 1;

  async function load() {
    const list = $("#list"); list.innerHTML = ui.skeletons(2);
    try {
      const d = await api.get("/refunds", { page, page_size: 8 });
      list.innerHTML = d.items.length ? d.items.map((r) => '<article class="review-card"><header><h3><a href="order.html?id=' + r.order_id + '">Order ' + ui.esc(r.order_number) + "</a> &middot; " + ui.esc(r.restaurant_name) + '</h3><span class="status status--' + KIND[r.status][0] + '">' + KIND[r.status][1] + "</span></header>" +
        "<p><strong>" + ui.money(r.amount) + "</strong> &middot; requested " + ui.fmtDate(r.created_at) + "</p><p>" + ui.esc(r.reason) + "</p>" +
        (r.rejection_reason ? '<p class="banner banner--bad"><strong>Restaurant\'s reply:</strong> ' + ui.esc(r.rejection_reason) + "</p>" : "") + "</article>").join("")
        : ui.emptyState("💸", "No refund requests", "If something goes wrong with a delivered order you can request a refund from its page.", '<a class="btn btn--dark" href="orders.html?status=DELIVERED">Delivered orders</a>');
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { page = n; load(); });
    } catch (e) { list.innerHTML = ui.emptyState("😕", "Couldn't load refunds", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }
  load();
})();
