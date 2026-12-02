(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  ui.renderChrome("home", { dark: true });

  const h = new Date().getHours();
  $("#hero-title").textContent = h < 5 ? "Hungry at midnight?" : h < 11 ? "What's for breakfast?" : h < 16 ? "What's for lunch?" : h < 19 ? "Time for a snack?" : "What's for dinner?";

  let mode = "restaurants";
  const input = $("#hero-q");
  $$modeButtons().forEach((b) => b.addEventListener("click", () => {
    mode = b.dataset.mode;
    $$modeButtons().forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    input.placeholder = mode === "dishes" ? "Search dishes, e.g. biryani" : "Search restaurants";
    input.focus();
  }));
  function $$modeButtons() { return ui.$$(".mode-switch button"); }

  $("#hero-search").addEventListener("submit", (e) => {
    e.preventDefault();
    const p = new URLSearchParams();
    if (mode === "dishes") p.set("tab", "dishes");
    if (input.value.trim()) p.set("q", input.value.trim());
    location.href = "restaurants.html" + (p.toString() ? "?" + p : "");
  });

  if (auth.isLoggedIn()) $("#owner-cta").hidden = true;

  async function load() {
    const grid = $("#open-grid");
    const [open, cuisines, fresh] = await Promise.allSettled([
      api.get("/restaurants", { is_open: true, page_size: 6, sort_by: "created_at", order: "desc" }),
      api.get("/restaurants/cuisines"),
      api.get("/menu", { is_available: true, page_size: 4, sort_by: "created_at", order: "desc" }),
    ]);

    if (open.status === "fulfilled") {
      grid.innerHTML = open.value.items.length
        ? open.value.items.map(ui.restaurantCard).join("")
        : ui.emptyState("🍽️", "No restaurants are open yet", "Restaurant owners can list their kitchen in a couple of minutes.", '<a class="btn btn--primary" href="register.html?role=RESTAURANT_OWNER">List your restaurant</a>');
      if (!open.value.items.length) grid.classList.remove("grid");
    } else {
      grid.classList.remove("grid");
      grid.innerHTML = ui.emptyState("😕", "Couldn't load restaurants", ui.apiMessage(open.reason), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", () => location.reload());
    }

    if (cuisines.status === "fulfilled" && cuisines.value.length) {
      $("#cuisine-section").hidden = false;
      $("#cuisine-chips").innerHTML = cuisines.value.map((c) => '<a class="chip" href="restaurants.html?cuisine=' + encodeURIComponent(c) + '">' + ui.esc(c) + "</a>").join("");
    }

    if (fresh.status === "fulfilled" && fresh.value.items.length) {
      $("#fresh").classList.remove("hidden");
      $("#fresh-list").innerHTML = fresh.value.items.map((d) =>
        '<a class="fresh-item" href="restaurant.html?id=' + d.restaurant_id + '"><div class="thumb">' + ui.mediaHtml(d.image_url, d.name, d.category_name || d.restaurant_name) +
        "</div><div><strong>" + ui.esc(d.name) + "</strong><small>" + ui.esc(d.restaurant_name) + '</small></div><span class="price">' + ui.money(d.price) + "</span></a>").join("");
    }
  }
  load();
})();
