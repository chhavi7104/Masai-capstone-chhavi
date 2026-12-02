(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner-orders");

  const state = { tab: "incoming", q: "", status: "", rest: "", from: "", to: "", page: 1 };
  const el = { q: $("#f-q"), status: $("#f-status"), rest: $("#f-rest"), from: $("#f-from"), to: $("#f-to") };
  let seenPending = null, items = [];

  const card = (o, fresh) =>
    '<article class="order-card' + (fresh ? " is-new" : "") + '" data-id="' + o.id + '"><div><h3><a href="owner-order.html?id=' + o.id + '">' + ui.esc(o.customer_name) + '</a></h3><p class="meta">' + ui.esc(o.order_number) + " &middot; " + ui.esc(o.restaurant_name) + " &middot; " + ui.fmtDateTime(o.created_at) + "</p>" +
    '<p class="meta">' + ui.esc(o.items_text) + '</p></div><div class="right">' + ui.statusBadge(o.status) + '<span class="amount">' + ui.money(o.total_amount) + "</span></div>" +
    '<div class="quick">' + CB.ops.buttons(o.actions.filter((a) => a !== "assign"), true) + '<a class="btn btn--ghost btn--sm" href="owner-order.html?id=' + o.id + '">Details</a></div></article>';

  async function loadStats() {
    try {
      const s = await api.get("/orders/stats", { restaurant_id: state.rest, date_from: state.from, date_to: state.to });
      const stat = (n, l, cls, href) => (href ? '<a class="stat ' + (cls || "") + '" href="' + href + '">' : '<div class="stat ' + (cls || "") + '">') + '<div class="num">' + n + '</div><div class="lbl">' + l + "</div>" + (href ? "</a>" : "</div>");
      $("#stats").innerHTML = stat(s.pending_orders, "Waiting for you", s.pending_orders ? "stat--alert" : "") + stat(s.active_orders, "In progress") + stat(s.today_orders, "Orders today") +
        stat(s.total_orders, state.from || state.to ? "Orders in range" : "Total orders") + stat(ui.money(s.gross_sales), "Sales") + stat(ui.money(s.average_order_value), "Average order") +
        stat(s.average_rating ? s.average_rating.toFixed(1) + " ★" : "–", s.rating_count + (s.rating_count === 1 ? " review" : " reviews"), "", "owner-reviews.html") +
        stat(s.pending_refunds, "Refund requests", s.pending_refunds ? "stat--alert" : "", "owner-refunds.html");
    } catch (e) { $("#stats").innerHTML = ""; }
  }

  let seq = 0;
  async function loadList(quiet) {
    const mine = ++seq, list = $("#list");
    if (!quiet) list.innerHTML = ui.skeletons(3);
    if (state.from && state.to && state.from > state.to) { $("#count").textContent = "The start date is after the end date."; list.innerHTML = ""; $("#pagination").innerHTML = ""; return; }
    const incoming = state.tab === "incoming";
    try {
      const d = await api.get("/orders", { status: incoming ? "PENDING" : state.status, q: state.q, restaurant_id: state.rest, date_from: state.from, date_to: state.to,
        sort_by: "created_at", order: incoming ? "asc" : "desc", page: state.page, page_size: 10 });
      if (mine !== seq) return;
      if (incoming) {
        const ids = new Set(d.items.map((o) => o.id));
        if (seenPending && [...ids].some((i) => !seenPending.has(i))) ui.toast("New order received!", "success");
        seenPending = ids;
      }
      items = d.items;
      $("#count").textContent = d.total + (d.total === 1 ? " order" : " orders") + (incoming ? " waiting for you" : "");
      list.innerHTML = d.items.length ? d.items.map((o) => card(o, incoming)).join("")
        : ui.emptyState(incoming ? "🎉" : "🧾", incoming ? "No orders waiting" : "No orders match", incoming ? "New paid orders will appear here automatically." : "Try clearing a filter.");
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; loadList(); });
    } catch (e) {
      if (mine !== seq || quiet) return;
      list.innerHTML = ui.emptyState("😕", "Couldn't load orders", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", () => loadList());
    }
  }
  const reloadAll = (quiet) => { loadStats(); loadList(quiet); };

  $("#list").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    const o = items.find((x) => x.id === Number(b.closest("[data-id]").dataset.id));
    ui.setBusy(b, true);
    const changed = await CB.ops.perform(b.dataset.op, o);
    if (changed) reloadAll(); else ui.setBusy(b, false);
  });

  const setTab = (tab) => {
    state.tab = tab; state.page = 1;
    ui.$$("[data-tab]").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    $("#status-field").classList.toggle("hidden", tab === "incoming");
    loadList();
  };
  ui.$$("[data-tab]").forEach((t) => t.addEventListener("click", () => setTab(t.dataset.tab)));
  const debounced = ui.debounce(() => reloadAll(), 300);
  el.q.addEventListener("input", () => { state.q = el.q.value.trim(); state.page = 1; debounced(); });
  [["status", "status"], ["rest", "rest"], ["from", "from"], ["to", "to"]].forEach(([k, s]) => el[k].addEventListener("change", () => { state[s] = el[k].value; state.page = 1; reloadAll(); }));
  $("#f-clear").addEventListener("click", () => { Object.assign(state, { q: "", status: "", rest: "", from: "", to: "", page: 1 }); Object.values(el).forEach((x) => (x.value = "")); reloadAll(); });
  $("#filters").addEventListener("submit", (e) => e.preventDefault());

  api.get("/restaurants/mine").then((rs) => { el.rest.innerHTML = '<option value="">All restaurants</option>' + rs.map((r) => '<option value="' + r.id + '">' + ui.esc(r.name) + "</option>").join(""); }).catch(() => {});
  setTab("incoming"); loadStats();
  ui.poll(() => { if (!document.querySelector(".modal-backdrop")) reloadAll(true); }, 20000);
})();
