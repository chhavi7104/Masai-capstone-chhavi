(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["DELIVERY_PARTNER"]);
  if (!user) return;
  ui.renderChrome("delivery");

  const root = $("#root");
  root.innerHTML = '<div class="stats" id="stats" aria-live="polite"></div>' +
    '<section><div class="section-head"><h2>Needs your response</h2><a class="btn btn--ghost btn--sm" href="delivery-assigned.html">All assigned</a></div><div class="order-list" id="assigned"></div></section><br>' +
    '<section><div class="section-head"><h2>Active deliveries</h2><a class="btn btn--ghost btn--sm" href="delivery-active.html">All active</a></div><div class="order-list" id="active"></div></section>';
  let known = null, cache = {};

  async function load(quiet) {
    try {
      const [s, a, act] = await Promise.all([api.get("/deliveries/stats"), api.get("/deliveries", { scope: "assigned", page_size: 5 }), api.get("/deliveries", { scope: "active", page_size: 5 })]);
      const stat = (n, l, cls) => '<div class="stat ' + (cls || "") + '"><div class="num">' + n + '</div><div class="lbl">' + l + "</div></div>";
      $("#stats").innerHTML = stat(s.awaiting_acceptance, "Waiting for you", s.awaiting_acceptance ? "stat--alert" : "") + stat(s.active, "Active") + stat(s.out_for_delivery, "Out for delivery") +
        stat(s.completed_today, "Delivered today") + stat(s.completed, "Delivered in total") + stat(s.total_assigned, "All assigned");
      cache = {}; [...a.items, ...act.items].forEach((d) => (cache[d.order_id] = d));
      const ids = new Set(a.items.map((d) => d.order_id));
      if (quiet && known && [...ids].some((i) => !known.has(i))) ui.toast("New delivery assigned to you!", "success");
      known = ids;
      $("#assigned").innerHTML = a.items.length ? a.items.map(ui.deliveryCard).join("") : ui.emptyState("✅", "Nothing waiting", "New assignments from restaurants will appear here.");
      $("#active").innerHTML = act.items.length ? act.items.map(ui.deliveryCard).join("") : ui.emptyState("🛵", "No active deliveries", "Accept an assigned order to get started.");
    } catch (e) { if (!quiet) root.innerHTML = ui.emptyState("😕", "Couldn't load your deliveries", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); const r = $("#retry"); if (r) r.addEventListener("click", () => location.reload()); }
  }

  root.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-op]"); if (!b) return;
    ui.setBusy(b, true);
    const changed = await CB.ops.perform(b.dataset.op, cache[Number(b.closest("[data-id]").dataset.id)]);
    if (changed) load(); else ui.setBusy(b, false);
  });
  load();
  ui.poll(() => { if (!document.querySelector(".modal-backdrop")) load(true); }, 20000);
})();
