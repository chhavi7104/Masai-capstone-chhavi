(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner");

  const list = $("#my-list");

  function card(r) {
    return '<article class="card manage-card" data-id="' + r.id + '"><div class="media">' + ui.mediaHtml(r.image_url, r.name, r.cuisine_type) + "</div>" +
      '<div class="manage-card__body"><div class="row row--between"><h3>' + ui.esc(r.name) + "</h3>" +
      '<label class="switch"><input type="checkbox" data-open' + (r.is_open ? " checked" : "") + '><span class="track"></span><span data-open-label>' + (r.is_open ? "Open" : "Closed") + "</span></label></div>" +
      '<p class="muted">' + ui.esc(r.cuisine_type) + " &middot; " + ui.esc(r.address) + "</p>" +
      '<p class="muted">' + r.item_count + (r.item_count === 1 ? " dish" : " dishes") + " &middot; " + ui.esc(ui.hoursText(r)) + "</p>" +
      '<div class="row"><a class="btn btn--dark btn--sm" href="owner-menu.html?restaurant_id=' + r.id + '">Manage menu</a>' +
      '<a class="btn btn--outline btn--sm" href="owner-restaurant.html?id=' + r.id + '">Edit details</a>' +
      '<a class="btn btn--ghost btn--sm" href="restaurant.html?id=' + r.id + '">View public page</a></div></div></article>';
  }

  async function load() {
    list.innerHTML = ui.skeletons(2);
    try {
      const rs = await api.get("/restaurants/mine");
      list.innerHTML = rs.length ? rs.map(card).join("") :
        ui.emptyState("🏪", "You haven't listed a restaurant yet", "Create your restaurant profile, then add categories and dishes to your menu.", '<a class="btn btn--primary" href="owner-restaurant.html">Add your first restaurant</a>');
    } catch (e) {
      list.innerHTML = ui.emptyState("😕", "Couldn't load your restaurants", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", load);
    }
  }

  list.addEventListener("change", async (e) => {
    const box = e.target.closest("[data-open]"); if (!box) return;
    const art = box.closest("[data-id]");
    const want = box.checked;
    box.disabled = true;
    try {
      const r = await api.patch("/restaurants/" + art.dataset.id, { is_open: want });
      $("[data-open-label]", art).textContent = r.is_open ? "Open" : "Closed";
      ui.toast(r.name + " is now " + (r.is_open ? "open" : "closed"), "success");
    } catch (err) { box.checked = !want; ui.toast(ui.apiMessage(err), "error"); }
    finally { box.disabled = false; }
  });

  api.get("/orders/stats").then((s) => {
    const stat = (n, l, cls, href) => (href ? '<a class="stat ' + (cls || "") + '" href="' + href + '">' : '<div class="stat ' + (cls || "") + '">') + '<div class="num">' + n + '</div><div class="lbl">' + l + "</div>" + (href ? "</a>" : "</div>");
    $("#owner-stats").innerHTML = stat(s.pending_orders, "Waiting for you", s.pending_orders ? "stat--alert" : "", "owner-orders.html") + stat(s.today_orders, "Orders today") + stat(s.active_orders, "In progress") +
      stat(ui.money(s.gross_sales), "Sales") + stat(s.average_rating ? s.average_rating.toFixed(1) + " ★" : "–", (s.rating_count || 0) + " reviews", "", "owner-reviews.html") +
      stat(s.pending_refunds, "Refund requests", s.pending_refunds ? "stat--alert" : "", "owner-refunds.html");
  }).catch(() => {});
  load();
})();
