(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");
  $("#subnav").innerHTML = ui.subnav("orders", ui.CUSTOMER_SUBNAV);

  const ACTIVE = ["PENDING", "ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY"];
  const p = ui.params();
  const state = { q: p.get("q") || "", status: p.get("status") || "", from: p.get("from") || "", to: p.get("to") || "", sort: p.get("sort") || "created_at:desc", page: Math.max(1, parseInt(p.get("page"), 10) || 1) };
  const el = { q: $("#f-q"), status: $("#f-status"), from: $("#f-from"), to: $("#f-to"), sort: $("#f-sort") };
  el.q.value = state.q; el.status.value = state.status; el.from.value = state.from; el.to.value = state.to; el.sort.value = state.sort;
  if (!el.sort.value) { el.sort.value = "created_at:desc"; state.sort = el.sort.value; }

  function syncUrl() {
    const u = new URLSearchParams();
    if (state.q) u.set("q", state.q); if (state.status) u.set("status", state.status); if (state.from) u.set("from", state.from);
    if (state.to) u.set("to", state.to); if (state.sort !== "created_at:desc") u.set("sort", state.sort); if (state.page > 1) u.set("page", state.page);
    history.replaceState(null, "", u.toString() ? "?" + u : location.pathname);
  }

  let seq = 0;
  async function load() {
    const mine = ++seq; syncUrl();
    const list = $("#list"); list.innerHTML = ui.skeletons(3);
    if (state.from && state.to && state.from > state.to) { $("#count").textContent = "The start date is after the end date."; list.innerHTML = ""; $("#pagination").innerHTML = ""; return; }
    const [sort_by, order] = state.sort.split(":");
    try {
      const d = await api.get("/orders", { q: state.q, status: state.status === "ACTIVE" ? ACTIVE : state.status, date_from: state.from, date_to: state.to, sort_by, order, page: state.page, page_size: 10 });
      if (mine !== seq) return;
      $("#count").textContent = d.total + (d.total === 1 ? " order" : " orders");
      list.innerHTML = d.items.length ? d.items.map((o) => ui.orderCard(o)).join("")
        : ui.emptyState("🧾", state.q || state.status || state.from || state.to ? "No orders match" : "No orders yet", state.q || state.status || state.from || state.to ? "Try clearing a filter." : "When you place an order it will show up here.",
          '<a class="btn btn--primary" href="restaurants.html">Browse restaurants</a>');
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; load(); window.scrollTo({ top: 0, behavior: "smooth" }); });
    } catch (e) {
      if (mine !== seq) return;
      list.innerHTML = ui.emptyState("😕", "Couldn't load your orders", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", load);
    }
  }

  const debounced = ui.debounce(load, 300);
  el.q.addEventListener("input", () => { state.q = el.q.value.trim(); state.page = 1; debounced(); });
  ["status", "from", "to", "sort"].forEach((k) => el[k].addEventListener("change", () => { state[k] = el[k].value; state.page = 1; load(); }));
  $("#f-clear").addEventListener("click", () => { Object.assign(state, { q: "", status: "", from: "", to: "", sort: "created_at:desc", page: 1 }); el.q.value = el.status.value = el.from.value = el.to.value = ""; el.sort.value = state.sort; load(); });
  $("#filters").addEventListener("submit", (e) => e.preventDefault());
  load();
})();
