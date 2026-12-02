(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require();
  if (!user) return;
  ui.renderChrome("notifications");

  const LINK = { CUSTOMER: "order.html?id=", RESTAURANT_OWNER: "owner-order.html?id=", DELIVERY_PARTNER: "delivery-order.html?id=", ADMIN: "owner-order.html?id=" };
  let page = 1;

  async function load() {
    const list = $("#list"); list.innerHTML = ui.skeletons(3);
    try {
      const d = await api.get("/notifications", { page, page_size: 15, unread_only: $("#unread-only").checked ? "true" : "" });
      list.innerHTML = d.items.length ? d.items.map((n) => '<div class="notif' + (n.is_read ? "" : " unread") + (n.type === "ORDER_REMINDER" ? " notif--reminder" : "") + '" data-id="' + n.id + '" data-order="' + (n.order_id || "") + '"><span class="dot" aria-hidden="true"></span><div><h3>' +
        ui.esc(n.title) + (n.is_read ? "" : ' <span class="sr-only">(unread)</span>') + "</h3><p>" + ui.esc(n.message) + "</p>" + (n.order_id ? '<p><a href="' + LINK[user.role] + n.order_id + '" data-open>View order</a></p>' : "") + "</div><time>" + ui.fmtDateTime(n.created_at) + "</time></div>").join("")
        : ui.emptyState("🔔", $("#unread-only").checked ? "You're all caught up" : "No notifications yet", "Order updates will appear here.");
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { page = n; load(); });
    } catch (e) { list.innerHTML = ui.emptyState("😕", "Couldn't load notifications", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>'); $("#retry").addEventListener("click", load); }
  }

  $("#list").addEventListener("click", async (e) => {
    const card = e.target.closest(".notif"); if (!card || !card.classList.contains("unread")) return;
    try { await api.patch("/notifications/" + card.dataset.id + "/read"); card.classList.remove("unread"); CB.shop.refreshBadges(); } catch (err) { /* ignore */ }
  });
  $("#read-all").addEventListener("click", async () => {
    try { await api.post("/notifications/read-all"); ui.toast("All notifications marked as read", "success"); load(); CB.shop.refreshBadges(); } catch (e) { ui.toast(ui.apiMessage(e), "error"); }
  });
  $("#unread-only").addEventListener("change", () => { page = 1; load(); });
  load();
})();
