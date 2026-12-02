(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["DELIVERY_PARTNER"]);
  if (!user) return;
  const page = $("main").dataset.scope; // assigned | active | history
  ui.renderChrome("delivery-" + page);

  const state = { q: "", scope: page === "history" ? "completed" : page, status: "", from: "", to: "", page: 1 };
  const el = { q: $("#f-q"), scope: $("#f-scope"), status: $("#f-status"), from: $("#f-from"), to: $("#f-to") };
  if (page !== "history") $("#scope-field").classList.add("hidden");
  if (page === "assigned") $("#f-status").closest(".field").classList.add("hidden");
  el.scope.value = "completed";
  let items = [], seq = 0;

  async function load(quiet) {
    const mine = ++seq, list = $("#list");
    if (!quiet) list.innerHTML = ui.skeletons(3);
    if (state.from && state.to && state.from > state.to) { $("#count").textContent = "The start date is after the end date."; list.innerHTML = ""; $("#pagination").innerHTML = ""; return; }
    try {
      const d = await api.get("/deliveries", { scope: state.scope === "completed" ? "completed" : page === "history" ? "all" : state.scope, q: state.q, status: state.status, date_from: state.from, date_to: state.to, page: state.page, page_size: 10 });
      if (mine !== seq) return;
      items = d.items;
      $("#count").textContent = d.total + (d.total === 1 ? " delivery" : " deliveries");
      const empty = { assigned: ["✅", "Nothing waiting for you", "New assignments from restaurants will appear here."], active: ["🛵", "No active deliveries", "Accept an assigned order to start."], history: ["📦", "No deliveries match", "Completed deliveries will be listed here."] }[page];
      list.innerHTML = d.items.length ? d.items.map(ui.deliveryCard).join("") : ui.emptyState(empty[0], empty[1], empty[2]);
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; load(); });
    } catch (e) {
      if (mine !== seq || quiet) return;
      list.innerHTML = ui.emptyState("😕", "Couldn't load deliveries", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", () => load());
    }
  }

  $("#list").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    ui.setBusy(b, true);
    const changed = await CB.ops.perform(b.dataset.op, items.find((x) => x.order_id === Number(b.closest("[data-id]").dataset.id)));
    if (changed) load(); else ui.setBusy(b, false);
  });
  const debounced = ui.debounce(() => load(), 300);
  el.q.addEventListener("input", () => { state.q = el.q.value.trim(); state.page = 1; debounced(); });
  ["scope", "status", "from", "to"].forEach((k) => el[k].addEventListener("change", () => { state[k] = el[k].value; state.page = 1; load(); }));
  $("#f-clear").addEventListener("click", () => { Object.assign(state, { q: "", status: "", from: "", to: "", page: 1, scope: page === "history" ? "completed" : page }); el.q.value = el.status.value = el.from.value = el.to.value = ""; el.scope.value = "completed"; load(); });
  $("#filters").addEventListener("submit", (e) => e.preventDefault());
  load();
  if (page !== "history") ui.poll(() => { if (!document.querySelector(".modal-backdrop")) load(true); }, 20000);
})();
