(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");
  $("#subnav").innerHTML = ui.subnav("reviews", ui.CUSTOMER_SUBNAV);

  const root = $("#root");
  root.innerHTML = '<div id="todo"></div><div class="stack" id="list"></div><nav class="pagination" id="pagination" aria-label="Pagination"></nav>';
  let page = 1;

  async function loadTodo() {
    try {
      const d = await api.get("/orders", { status: "DELIVERED", page_size: 50 });
      const todo = d.items.filter((o) => o.actions.includes("review"));
      $("#todo").innerHTML = todo.length ? '<section class="panel"><h2>Waiting for your review</h2><div class="order-list">' + todo.map((o) => ui.orderCard(o)).join("") + "</div></section><br>" : "";
    } catch (e) { /* optional section */ }
  }

  async function load() {
    const list = $("#list"); list.innerHTML = ui.skeletons(2);
    try {
      const d = await api.get("/reviews/mine", { page, page_size: 8 });
      list.innerHTML = d.items.length ? d.items.map((r) => '<article class="review-card"><header><h3><a href="restaurant.html?id=' + r.restaurant_id + '">' + ui.esc(r.restaurant_name) + "</a></h3><span>" + ui.stars(r.rating) + ' <span class="muted">' + ui.fmtDate(r.created_at) + "</span></span></header>" +
        (r.comment ? "<p>" + ui.esc(r.comment) + "</p>" : '<p class="muted">No comment</p>') + '<p class="meta muted"><a href="order.html?id=' + r.order_id + '">Order ' + ui.esc(r.order_number) + "</a></p></article>").join("")
        : ui.emptyState("⭐", "No reviews yet", "After an order is delivered you can rate it here.", '<a class="btn btn--dark" href="orders.html">My orders</a>');
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { page = n; load(); });
    } catch (e) { list.innerHTML = ui.emptyState("😕", "Couldn't load your reviews", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }
  loadTodo(); load();
})();
