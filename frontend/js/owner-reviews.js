(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner-reviews");

  const state = { rest: "", rating: "", page: 1 };

  async function loadSummary() {
    try {
      const s = await api.get("/reviews/owner/summary", { restaurant_id: state.rest });
      const max = Math.max(1, ...Object.values(s.distribution));
      $("#summary").innerHTML = s.count
        ? '<div class="rating-big"><div><div class="score">' + s.average.toFixed(1) + "</div>" + ui.stars(Math.round(s.average)) + '<p class="muted">' + s.count + (s.count === 1 ? " review" : " reviews") + '</p></div><div class="bars">' +
          [5, 4, 3, 2, 1].map((n) => '<div class="bar-row"><span>' + n + '★</span><div class="bar"><span class="w' + Math.round((s.distribution[n] / max) * 10) + '"></span></div><span>' + s.distribution[n] + "</span></div>").join("") + "</div></div>"
        : '<p class="muted">No reviews yet. Customers can review an order once it has been delivered.</p>';
    } catch (e) { $("#summary").innerHTML = '<p class="muted">Couldn\'t load the rating summary.</p>'; }
  }

  async function load() {
    const list = $("#list"); list.innerHTML = ui.skeletons(2);
    try {
      const d = await api.get("/reviews/owner", { restaurant_id: state.rest, rating: state.rating, page: state.page, page_size: 8 });
      list.innerHTML = d.items.length ? d.items.map((r) => '<article class="review-card"><header><h3>' + ui.esc(r.reviewer_name) + ' <span class="muted">&middot; ' + ui.esc(r.restaurant_name) + "</span></h3><span>" + ui.stars(r.rating) + ' <span class="muted">' + ui.fmtDate(r.created_at) + "</span></span></header>" +
        (r.comment ? "<p>" + ui.esc(r.comment) + "</p>" : '<p class="muted">No comment</p>') + '<p class="meta muted"><a href="owner-order.html?id=' + r.order_id + '">Order ' + ui.esc(r.order_number) + "</a></p></article>").join("")
        : ui.emptyState("⭐", "No reviews match", "Try another restaurant or rating.");
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; load(); });
    } catch (e) { list.innerHTML = ui.emptyState("😕", "Couldn't load reviews", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }

  $("#f-rest").addEventListener("change", (e) => { state.rest = e.target.value; state.page = 1; loadSummary(); load(); });
  $("#f-rating").addEventListener("change", (e) => { state.rating = e.target.value; state.page = 1; load(); });
  $("#filters").addEventListener("submit", (e) => e.preventDefault());
  api.get("/restaurants/mine").then((rs) => { $("#f-rest").innerHTML = '<option value="">All restaurants</option>' + rs.map((r) => '<option value="' + r.id + '">' + ui.esc(r.name) + "</option>").join(""); }).catch(() => {});
  loadSummary(); load();
})();
