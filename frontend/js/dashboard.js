(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("dashboard");

  $("#greeting").textContent = "Hi, " + user.full_name.split(" ")[0];

  function renderProfileCard(u) {
    const steps = [["Add your name", true], ["Add a phone number", !!u.phone], ["Upload a photo", !!u.profile_picture_url]];
    const done = steps.filter((s) => s[1]).length;
    const av = u.profile_picture_url
      ? '<img class="avatar avatar--lg" src="' + ui.esc(ui.assetUrl(u.profile_picture_url)) + '" alt="Your profile photo">'
      : '<span class="avatar avatar--lg" aria-hidden="true">' + ui.esc(ui.initials(u.full_name)) + "</span>";
    const missing = steps.filter((s) => !s[1]).map((s) => "<li>" + s[0] + "</li>").join("");
    $("#profile-card").innerHTML =
      '<div class="stack">' + av + "<div><h3>" + ui.esc(u.full_name) + '</h3><p class="muted">' + ui.esc(u.email) + "</p></div>" +
      "<div><strong>Profile " + Math.round((done / steps.length) * 100) + '% complete</strong><div class="completeness" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + Math.round((done / steps.length) * 100) + '"><span data-w="' + Math.round((done / steps.length) * 100) + '"></span></div>' +
      (missing ? '<ul class="muted">' + missing + "</ul>" : '<p class="muted">All set.</p>') + "</div>" +
      '<a class="btn btn--outline btn--block" href="profile.html">Edit profile</a></div>';
    const bar = $("[data-w]", $("#profile-card"));
    requestAnimationFrame(() => { bar.style.width = bar.dataset.w + "%"; });
  }
  renderProfileCard(user);
  api.get("/users/me").then((u) => { auth.updateUser(u); renderProfileCard(u); }).catch(() => {});

  api.get("/orders/stats").then((st) => {
    const stat = (n, l, href) => (href ? '<a class="stat" href="' + href + '">' : '<div class="stat">') + '<div class="num">' + n + '</div><div class="lbl">' + l + "</div>" + (href ? "</a>" : "</div>");
    $("#stats").innerHTML = stat(st.total_orders, "Orders placed", "orders.html") + stat(st.active_orders, "In progress", "orders.html?status=ACTIVE") + stat(ui.money(st.total_spent), "Total spent", "insights.html");
  }).catch(() => {});
  $("#dash-search").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("#dash-q").value.trim();
    location.href = "restaurants.html" + (q ? "?q=" + encodeURIComponent(q) : "");
  });

  async function fill(sel, path, query, render, emptyMsg) {
    const grid = $(sel);
    grid.innerHTML = ui.skeletons(3);
    try {
      const d = await api.get(path, query);
      if (!d.items.length) { grid.className = ""; grid.innerHTML = ui.emptyState("🍽️", emptyMsg[0], emptyMsg[1]); return; }
      grid.innerHTML = d.items.map(render).join("");
    } catch (e) {
      grid.className = ""; grid.innerHTML = ui.emptyState("😕", "Couldn't load this section", ui.apiMessage(e));
    }
  }
  api.get("/orders", { status: ["PENDING", "ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY"], page_size: 3 }).then((d) => {
    if (!d.items.length) return;
    $("#orders-section").hidden = false;
    $("#active-orders").innerHTML = d.items.map((o) => ui.orderCard(o)).join("");
  }).catch(() => {});
  fill("#open-grid", "/restaurants", { is_open: true, page_size: 3, sort_by: "created_at", order: "desc" }, ui.restaurantCard, ["Nothing is open right now", "Check back at mealtime."]);
  fill("#new-grid", "/menu", { is_available: true, page_size: 3, sort_by: "created_at", order: "desc" }, (d) => ui.dishCard(d, { showRestaurant: true }), ["No dishes yet", "New dishes will show up here."]);
})();
