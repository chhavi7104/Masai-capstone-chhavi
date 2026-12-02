(function () {
  const { ui, api } = CB;
  const $ = ui.$;
  ui.renderChrome("restaurants");

  const p = ui.params();
  const state = {
    tab: p.get("tab") === "dishes" ? "dishes" : "restaurants",
    page: Math.max(1, parseInt(p.get("page"), 10) || 1),
    rq: "", cuisine: p.get("cuisine") || "", open: p.get("open") === "1", rsort: p.get("sort") || "name:asc",
    dq: "", min: p.get("min") || "", max: p.get("max") || "", dsort: p.get("sort") || "name:asc", veg: p.get("veg") === "1", avail: p.get("avail") === "1",
  };
  state[state.tab === "dishes" ? "dq" : "rq"] = p.get("q") || "";

  const els = {
    rForm: $("#filters-restaurants"), dForm: $("#filters-dishes"), chips: $("#cuisine-chips"),
    results: $("#results"), count: $("#result-count"), pager: $("#pagination"),
  };
  $("#r-q").value = state.rq; $("#r-sort").value = state.rsort; $("#r-open").checked = state.open;
  $("#d-q").value = state.dq; $("#d-min").value = state.min; $("#d-max").value = state.max; $("#d-sort").value = state.dsort;
  $("#d-veg").checked = state.veg; $("#d-avail").checked = state.avail;
  // a stale sort value from the other tab would leave the <select> blank
  if (!$("#r-sort").value) { $("#r-sort").value = "name:asc"; state.rsort = "name:asc"; }
  if (!$("#d-sort").value) { $("#d-sort").value = "name:asc"; state.dsort = "name:asc"; }

  function syncUrl() {
    const u = new URLSearchParams();
    if (state.tab === "dishes") {
      u.set("tab", "dishes");
      if (state.dq) u.set("q", state.dq);
      if (state.min) u.set("min", state.min);
      if (state.max) u.set("max", state.max);
      if (state.dsort !== "name:asc") u.set("sort", state.dsort);
      if (state.veg) u.set("veg", "1");
      if (state.avail) u.set("avail", "1");
    } else {
      if (state.rq) u.set("q", state.rq);
      if (state.cuisine) u.set("cuisine", state.cuisine);
      if (state.open) u.set("open", "1");
      if (state.rsort !== "name:asc") u.set("sort", state.rsort);
    }
    if (state.page > 1) u.set("page", state.page);
    history.replaceState(null, "", u.toString() ? "?" + u : location.pathname);
  }

  function showTab() {
    const dishes = state.tab === "dishes";
    els.rForm.classList.toggle("hidden", dishes);
    els.chips.classList.toggle("hidden", dishes);
    els.dForm.classList.toggle("hidden", !dishes);
    ui.$$("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === state.tab)));
  }

  let seq = 0;
  async function load() {
    const mine = ++seq;
    syncUrl();
    els.results.className = "grid";
    els.results.innerHTML = ui.skeletons(6);
    try {
      let data;
      if (state.tab === "restaurants") {
        const [sort_by, order] = state.rsort.split(":");
        data = await api.get("/restaurants", { q: state.rq, cuisine_type: state.cuisine, is_open: state.open ? "true" : "", sort_by, order, page: state.page, page_size: CB.config.PAGE_SIZE });
      } else {
        if (state.min !== "" && state.max !== "" && Number(state.min) > Number(state.max)) {
          els.count.textContent = "Minimum price is higher than the maximum. Adjust the price range to see dishes.";
          els.results.innerHTML = ""; els.pager.innerHTML = ""; return;
        }
        const [sort_by, order] = state.dsort.split(":");
        data = await api.get("/menu", { q: state.dq, min_price: state.min, max_price: state.max, is_vegetarian: state.veg ? "true" : "", is_available: state.avail ? "true" : "", sort_by, order, page: state.page, page_size: CB.config.PAGE_SIZE });
      }
      if (mine !== seq) return;
      const noun = state.tab === "restaurants" ? "restaurant" : "dish";
      els.count.textContent = data.total + " " + (state.tab === "restaurants" ? (data.total === 1 ? "restaurant" : "restaurants") : (data.total === 1 ? "dish" : "dishes")) + " found";
      if (!data.items.length) {
        els.results.className = "";
        els.results.innerHTML = ui.emptyState("🔍", "No " + noun + "s match", "Try a different search term or clear a filter.", '<button class="btn btn--dark" id="clear">Clear filters</button>');
        $("#clear").addEventListener("click", clearFilters);
      } else {
        els.results.innerHTML = data.items.map((x) => state.tab === "restaurants" ? ui.restaurantCard(x) : ui.dishCard(x, { showRestaurant: true })).join("");
      }
      ui.renderPagination(els.pager, data.page, data.pages, (n) => { state.page = n; load(); window.scrollTo({ top: 0, behavior: "smooth" }); });
    } catch (e) {
      if (mine !== seq) return;
      els.count.textContent = "";
      els.results.className = "";
      els.results.innerHTML = ui.emptyState("😕", "Couldn't load results", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", load);
    }
  }

  function clearFilters() {
    if (state.tab === "restaurants") { state.rq = ""; state.cuisine = ""; state.open = false; $("#r-q").value = ""; $("#r-open").checked = false; markChips(); }
    else { state.dq = ""; state.min = ""; state.max = ""; state.veg = false; state.avail = false; ["#d-q", "#d-min", "#d-max"].forEach((s) => ($(s).value = "")); $("#d-veg").checked = false; $("#d-avail").checked = false; }
    state.page = 1; load();
  }

  // ---- wiring ----
  const debounced = ui.debounce((fn) => fn(), 300);
  const bind = (sel, key, kind, isCheck) => $(sel).addEventListener(kind || "input", (e) => {
    state[key] = isCheck ? e.target.checked : e.target.value.trim(); state.page = 1;
    (kind === "change" || isCheck) ? load() : debounced(load);
  });
  bind("#r-q", "rq"); bind("#r-sort", "rsort", "change"); bind("#r-open", "open", "change", true);
  bind("#d-q", "dq"); bind("#d-min", "min"); bind("#d-max", "max"); bind("#d-sort", "dsort", "change");
  bind("#d-veg", "veg", "change", true); bind("#d-avail", "avail", "change", true);
  [els.rForm, els.dForm].forEach((f) => f.addEventListener("submit", (e) => e.preventDefault()));

  ui.$$("[data-tab]").forEach((b) => b.addEventListener("click", () => {
    if (state.tab === b.dataset.tab) return;
    state.tab = b.dataset.tab; state.page = 1; showTab(); load();
  }));

  function markChips() {
    ui.$$(".chip", els.chips).forEach((c) => c.setAttribute("aria-pressed", String((c.dataset.cuisine || "") === state.cuisine)));
  }
  els.chips.addEventListener("click", (e) => {
    const c = e.target.closest(".chip"); if (!c) return;
    state.cuisine = c.dataset.cuisine || ""; state.page = 1; markChips(); load();
  });
  api.get("/restaurants/cuisines").then((list) => {
    els.chips.innerHTML = '<button type="button" class="chip" data-cuisine="" aria-pressed="false">All cuisines</button>' +
      list.map((c) => '<button type="button" class="chip" data-cuisine="' + ui.esc(c) + '" aria-pressed="false">' + ui.esc(c) + "</button>").join("");
    markChips();
  }).catch(() => {});

  showTab();
  load();
})();
