(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");
  $("#subnav").innerHTML = ui.subnav("insights", ui.CUSTOMER_SUBNAV);
  const root = $("#root");
  let busy = false;

  const tenths = (v, max) => Math.round((v / Math.max(max, 1)) * 10);
  const stat = (n, l) => '<div class="stat"><div class="num">' + n + '</div><div class="lbl">' + l + "</div></div>";

  function aiCard(ai) {
    const tag = ai.source === "gemini" ? '<span class="ai-tag">AI</span>' : "";
    const notice = ai.message ? '<p class="banner banner--info" role="status">' + ui.esc(ai.message) + "</p>" : "";
    return '<section class="ai-card" aria-labelledby="ai-h"><h2 id="ai-h">' + tag + " Your food summary</h2>" + notice +
      "<p>" + ui.esc(ai.summary) + "</p>" + (ai.patterns.length ? "<ul>" + ai.patterns.map((p) => "<li>" + ui.esc(p) + "</li>").join("") + "</ul>" : "") +
      (ai.source === "gemini" ? '<p class="disclaimer">' + ui.esc(ai.disclaimer) + (ai.cached ? " (saved result)" : "") + "</p>" : "") + "</section>";
  }

  function recoGrid(ai) {
    if (!ai.recommendations.length) return "";
    return '<section><div class="section-head"><h2>You might like</h2></div><div class="reco-grid">' + ai.recommendations.map((r) =>
      '<article class="reco"><div class="media">' + ui.mediaHtml(r.image_url, r.name, r.restaurant_name) + '</div><div class="reco__body">' +
      '<h3><span class="diet ' + (r.is_vegetarian ? "diet--veg" : "diet--nonveg") + '" role="img" aria-label="' + (r.is_vegetarian ? "Vegetarian" : "Non-vegetarian") + '"></span> ' + ui.esc(r.name) + "</h3>" +
      '<a class="dish__rest" href="restaurant.html?id=' + r.restaurant_id + '">' + ui.esc(r.restaurant_name) + '</a><p class="why">' + ui.esc(r.reason) + "</p>" +
      '<div class="reco__foot"><span class="price">' + ui.money(r.price) + '</span><button type="button" class="btn btn--primary btn--sm" data-add="' + r.item_id + '" aria-label="Add ' + ui.esc(r.name) + ' to cart">Add</button></div></div></article>').join("") + "</div></section>";
  }

  function render(d) {
    $("#refresh").classList.toggle("hidden", !d.has_orders);
    if (!d.has_orders) {
      root.innerHTML = ui.emptyState("📊", "No insights yet", "Once you've placed and paid for a few orders, you'll see your favourite dishes, spending and personalised recommendations here.", '<a class="btn btn--primary" href="restaurants.html">Find something to eat</a>');
      return;
    }
    const s = d.summary, maxQty = Math.max(...d.top_items.map((t) => t.quantity)), maxOrders = Math.max(...d.favorite_restaurants.map((f) => f.orders)), maxSpend = Math.max(...d.monthly_spend.map((m) => Number(m.spent)));
    root.innerHTML =
      '<div class="fact-grid" aria-label="Highlights">' + d.facts.map((f) => '<div class="fact">' + ui.esc(f) + "</div>").join("") + "</div>" +
      '<div class="stats">' + stat(s.order_count, "Orders") + stat(ui.money(s.total_spent), "Total spent") + stat(ui.money(s.average_order_value), "Average order") + stat(ui.money(s.spent_this_month), "Spent this month") + "</div>" +
      aiCard(d.ai) +
      '<div class="insight-cols"><section class="panel"><h2>Most ordered dishes</h2><ol class="rank">' + d.top_items.map((t) =>
        '<li><div><strong>' + ui.esc(t.name) + "</strong><small>" + ui.esc(t.restaurant_name) + '</small></div><span class="num">' + t.quantity + '×</span><div class="bar" aria-hidden="true"><span class="w' + tenths(t.quantity, maxQty) + '"></span></div></li>').join("") + "</ol></section>" +
      '<section class="panel"><h2>Favourite restaurants</h2><ol class="rank">' + d.favorite_restaurants.map((f) =>
        '<li><div><strong><a href="restaurant.html?id=' + f.restaurant_id + '">' + ui.esc(f.name) + "</a></strong><small>" + ui.money(f.spent) + ' spent</small></div><span class="num">' + f.orders + (f.orders === 1 ? " order" : " orders") + '</span><div class="bar" aria-hidden="true"><span class="w' + tenths(f.orders, maxOrders) + '"></span></div></li>').join("") + "</ol></section></div>" +
      '<section class="panel"><h2>Spending by month</h2><div class="month-chart">' + d.monthly_spend.map((m) =>
        '<div class="month-row"><span>' + ui.esc(m.label) + '</span><div class="bar" aria-hidden="true"><span class="w' + tenths(Number(m.spent), maxSpend) + '"></span></div><span class="amt">' + (m.orders ? ui.money(m.spent) : "–") + "</span></div>").join("") + "</div></section><br>" +
      recoGrid(d.ai);
  }

  async function load(refresh) {
    if (busy) return;
    busy = true;
    root.innerHTML = '<div class="ai-card"><div class="ai-loading" role="status"><span class="spinner" aria-hidden="true"></span>' + (refresh ? "Asking the AI again…" : "Analysing your orders…") + "</div></div>" + ui.skeletons(2);
    try { render(await api.get("/insights/me", refresh ? { refresh: "true" } : {})); }
    catch (e) {
      root.innerHTML = ui.emptyState("😕", e.status === 429 ? "Slow down a little" : "Couldn't load your insights", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>');
      $("#retry").addEventListener("click", () => load(false));
    } finally { busy = false; }
  }
  $("#refresh").addEventListener("click", () => load(true));
  load(false);
})();
