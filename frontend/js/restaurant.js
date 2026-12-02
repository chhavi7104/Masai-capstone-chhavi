(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  ui.renderChrome("restaurants");

  const id = parseInt(ui.params().get("id"), 10);
  const state = { cat: "", q: "", min: "", max: "", sort: "name:asc", veg: false, avail: false, page: 1 };

  function fail(title, text) {
    $("#rest-head").innerHTML = "";
    const box = $("#rest-error");
    box.classList.remove("hidden");
    box.innerHTML = ui.emptyState("🍽️", title, text, '<a class="btn btn--dark" href="restaurants.html">Browse restaurants</a>');
  }

  async function init() {
    if (!id) return fail("We couldn't find that restaurant", "The link may be incomplete.");
    $("#rest-head").innerHTML = '<div class="rest-hero"><div class="container rest-hero__grid"><div class="skeleton" aria-hidden="true"></div></div></div>';
    let r;
    try { r = await api.get("/restaurants/" + id); }
    catch (e) {
      return e.status === 404 ? fail("We couldn't find that restaurant", "It may have been removed by its owner.") : fail("Couldn't load this restaurant", ui.apiMessage(e));
    }
    document.title = r.name + " | CampusBite";
    const phone = r.phone ? '<div><strong>Phone</strong>' + ui.esc(r.phone) + "</div>" : "";
    $("#rest-head").innerHTML =
      '<section class="rest-hero"><div class="container rest-hero__grid"><div>' +
      '<p><a class="link-light" href="restaurants.html">&larr; All restaurants</a></p>' +
      "<h1>" + ui.esc(r.name) + '</h1><div class="row"><span class="badge ' + (r.is_open ? "badge--open" : "badge--closed") + '">' + (r.is_open ? "Open" : "Closed right now") + "</span><span>" + ui.esc(r.cuisine_type) + "</span>" +
      (r.rating_count ? '<span class="stars">★ ' + r.rating_avg.toFixed(1) + ' <span class="link-light">(' + r.rating_count + (r.rating_count === 1 ? " review" : " reviews") + ")</span></span>" : "") + "</div>" +
      (r.description ? '<p class="lead">' + ui.esc(r.description) + "</p>" : "") +
      '<div class="facts"><div><strong>Hours</strong>' + ui.esc(ui.hoursText(r)) + "</div><div><strong>Find us</strong>" + ui.esc(r.address) + "</div>" + phone + "</div>" +
      '</div><div class="media">' + ui.mediaHtml(r.image_url, r.name, r.cuisine_type) + "</div></div></section>";

    const me = auth.getUser();
    if (me && me.role === "RESTAURANT_OWNER" && me.id === r.owner_id) {
      const a = $("#manage-link"); a.href = "owner-menu.html?restaurant_id=" + r.id; a.classList.remove("hidden");
    }
    $("#menu-section").hidden = false;
    loadCategories();
    loadMenu();
    loadReviews();
  }

  let reviewPage = 1;
  async function loadReviews(more) {
    try {
      if (!more) {
        const s = await api.get("/reviews/summary", { restaurant_id: id });
        if (!s.count) return;
        $("#reviews-section").hidden = false;
        const max = Math.max(1, ...Object.values(s.distribution));
        $("#review-summary").innerHTML = '<div class="panel rating-big"><div><div class="score">' + s.average.toFixed(1) + "</div>" + ui.stars(Math.round(s.average)) + '<p class="muted">' + s.count + (s.count === 1 ? " review" : " reviews") + '</p></div><div class="bars">' +
          [5, 4, 3, 2, 1].map((n) => '<div class="bar-row"><span>' + n + '★</span><div class="bar"><span class="w' + Math.round((s.distribution[n] / max) * 10) + '"></span></div><span>' + s.distribution[n] + "</span></div>").join("") + "</div></div>";
        reviewPage = 1; $("#review-list").innerHTML = "";
      }
      const d = await api.get("/reviews", { restaurant_id: id, page: reviewPage, page_size: 5 });
      $("#review-list").insertAdjacentHTML("beforeend", d.items.map((r) => '<article class="review-card"><header><h3>' + ui.esc(r.reviewer_name) + "</h3><span>" + ui.stars(r.rating) + ' <span class="muted">' + ui.fmtDate(r.created_at) + "</span></span></header>" +
        (r.comment ? "<p>" + ui.esc(r.comment) + "</p>" : "") + "</article>").join(""));
      $("#more-reviews").classList.toggle("hidden", d.page >= d.pages);
    } catch (e) { /* reviews are optional */ }
  }
  $("#more-reviews").addEventListener("click", () => { reviewPage++; loadReviews(true); });

  async function loadCategories() {
    try {
      const cats = await api.get("/categories", { restaurant_id: id });
      const box = $("#category-chips");
      if (!cats.length) { box.classList.add("hidden"); return; }
      box.innerHTML = '<button type="button" class="chip" data-cat="" aria-pressed="true">All</button>' +
        cats.map((c) => '<button type="button" class="chip" data-cat="' + c.id + '" aria-pressed="false">' + ui.esc(c.name) + "</button>").join("");
      box.onclick = (e) => {
        const b = e.target.closest(".chip"); if (!b) return;
        state.cat = b.dataset.cat; state.page = 1;
        ui.$$(".chip", box).forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
        loadMenu();
      };
    } catch (e) { $("#category-chips").classList.add("hidden"); }
  }

  let seq = 0;
  async function loadMenu() {
    const mine = ++seq;
    const grid = $("#menu-grid"), count = $("#result-count");
    if (state.min !== "" && state.max !== "" && Number(state.min) > Number(state.max)) {
      count.textContent = "Minimum price is higher than the maximum. Adjust the price range to see dishes.";
      grid.innerHTML = ""; $("#pagination").innerHTML = ""; return;
    }
    grid.className = "grid"; grid.innerHTML = ui.skeletons(6);
    const [sort_by, order] = state.sort.split(":");
    try {
      const data = await api.get("/menu", {
        restaurant_id: id, category_id: state.cat, q: state.q, min_price: state.min, max_price: state.max,
        is_vegetarian: state.veg ? "true" : "", is_available: state.avail ? "true" : "", sort_by, order, page: state.page, page_size: CB.config.PAGE_SIZE,
      });
      if (mine !== seq) return;
      count.textContent = data.total + (data.total === 1 ? " dish" : " dishes");
      if (!data.items.length) {
        grid.className = "";
        const filtered = state.cat || state.q || state.min || state.max || state.veg || state.avail;
        grid.innerHTML = filtered
          ? ui.emptyState("🔍", "No dishes match", "Try a different search or widen the price range.")
          : ui.emptyState("📝", "The menu is still being written", "This restaurant hasn't added any dishes yet. Check back soon.");
      } else {
        grid.innerHTML = data.items.map((d) => ui.dishCard(d)).join("");
      }
      ui.renderPagination($("#pagination"), data.page, data.pages, (n) => { state.page = n; loadMenu(); $("#menu-section").scrollIntoView({ behavior: "smooth" }); });
    } catch (e) {
      if (mine !== seq) return;
      grid.className = "";
      grid.innerHTML = ui.emptyState("😕", "Couldn't load the menu", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", loadMenu);
    }
  }

  const debounced = ui.debounce(loadMenu, 300);
  const bind = (sel, key, isCheck, immediate) => $(sel).addEventListener(isCheck || immediate ? "change" : "input", (e) => {
    state[key] = isCheck ? e.target.checked : e.target.value.trim(); state.page = 1;
    isCheck || immediate ? loadMenu() : debounced();
  });
  bind("#m-q", "q"); bind("#m-min", "min"); bind("#m-max", "max");
  bind("#m-sort", "sort", false, true); bind("#m-veg", "veg", true); bind("#m-avail", "avail", true);
  $("#menu-filters").addEventListener("submit", (e) => e.preventDefault());

  init();
})();
