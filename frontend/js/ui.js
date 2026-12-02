/* Shared UI helpers: escaping, toasts, nav/footer, modals, cards, pagination. */
(function () {
  const CB = (window.CB = window.CB || {});
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ESC[c]);
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  /* ---------- formatting ---------- */
  const assetUrl = (p) => (!p ? null : /^https?:\/\//i.test(p) ? p : CB.config.API_BASE + p);
  const money = (n) => {
    const v = Number(n);
    return "₹" + v.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 });
  };
  const fmtTime = (t) => {
    if (!t) return "";
    const [h, m] = t.split(":").map(Number);
    return (h % 12 || 12) + ":" + String(m).padStart(2, "0") + " " + (h >= 12 ? "PM" : "AM");
  };
  const hoursText = (r) => (r.opening_time && r.closing_time ? fmtTime(r.opening_time) + " – " + fmtTime(r.closing_time) : "Hours not listed");
  const initials = (name) => (name || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const params = () => new URLSearchParams(location.search);

  const EMOJI = [
    [/pizza/i, "🍕"], [/burger/i, "🍔"], [/pasta|spaghetti|italian|lasagna/i, "🍝"], [/noodle|ramen|chow|chinese|manchurian/i, "🍜"],
    [/dosa|idli|uttapam|south/i, "🥞"], [/biryani|pulao|rice/i, "🍚"], [/momo|dumpling|samosa|chaat/i, "🥟"],
    [/thali|curry|dal|paneer|indian|tikka|butter/i, "🍛"], [/roll|wrap|shawarma|burrito/i, "🌯"], [/taco|mexican|nacho/i, "🌮"],
    [/sandwich|toast|sub/i, "🥪"], [/fries|chips/i, "🍟"], [/salad|healthy|bowl/i, "🥗"], [/sushi|japanese/i, "🍣"],
    [/coffee|tea|chai|cafe/i, "☕"], [/shake|juice|smoothie|lassi|drink|beverage|soda|mojito/i, "🥤"],
    [/cake|brownie|dessert|sweet|ice ?cream|pastry|waffle|donut/i, "🍰"], [/egg|omelette|breakfast/i, "🍳"], [/chicken|grill|bbq|kebab/i, "🍗"],
  ];
  function placeholder(label, extra) {
    const text = (label || "") + " " + (extra || "");
    const hit = EMOJI.find(([re]) => re.test(text));
    let h = 0; for (const c of String(label)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return '<div class="ph ph-' + (h % 8) + '" role="img" aria-label="' + esc(label) + '">' + (hit ? hit[1] : "🍽️") + "</div>";
  }
  const mediaHtml = (url, label, extra) =>
    url ? '<img src="' + esc(assetUrl(url)) + '" alt="' + esc(label) + '" loading="lazy">' : placeholder(label, extra);

  /* ---------- toasts ---------- */
  function toast(message, type) {
    let box = $("#toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    const t = document.createElement("div");
    t.className = "toast toast--" + (type || "info");
    t.setAttribute("role", type === "error" ? "alert" : "status");
    t.textContent = message; // textContent: never interpret message as HTML
    const remove = () => t.remove();
    t.addEventListener("click", remove);
    box.appendChild(t);
    setTimeout(remove, type === "error" ? 6500 : 4000);
  }
  const apiMessage = (e) => (e && e.message) || "Something went wrong. Please try again.";

  /* ---------- buttons / forms ---------- */
  function setBusy(btn, busy, busyLabel) {
    if (!btn) return;
    if (busy) {
      btn.dataset.label = btn.innerHTML; btn.disabled = true;
      btn.innerHTML = '<span class="spinner" aria-hidden="true"></span>' + (busyLabel ? esc(busyLabel) : "");
    } else { btn.disabled = false; if (btn.dataset.label != null) btn.innerHTML = btn.dataset.label; }
  }
  function clearFormErrors(form) {
    $$(".field--invalid", form).forEach((f) => f.classList.remove("field--invalid"));
    $$(".field-error", form).forEach((e) => e.remove());
    const fe = $(".form-error", form); if (fe) fe.textContent = "";
  }
  /** Show API validation errors next to their fields; fall back to the form-level banner. */
  function showFormError(form, err) {
    clearFormErrors(form);
    let placed = 0;
    ((err && err.details) || []).forEach((d) => {
      const input = form.elements[d.field];
      if (input && input.closest) {
        const field = input.closest(".field");
        if (field) {
          field.classList.add("field--invalid");
          const p = document.createElement("p"); p.className = "field-error"; p.textContent = d.message;
          field.appendChild(p); placed++;
        }
      }
    });
    if (!placed) { const fe = $(".form-error", form); if (fe) fe.textContent = apiMessage(err); else toast(apiMessage(err), "error"); }
  }

  /* ---------- modal ---------- */
  function modal(opts) {
    const back = document.createElement("div");
    back.className = "modal-backdrop";
    back.innerHTML = '<div class="modal" role="dialog" aria-modal="true" aria-label="' + esc(opts.title) + '"><h2>' + esc(opts.title) + "</h2>" + opts.html + "</div>";
    const opener = document.activeElement;
    const close = () => { document.removeEventListener("keydown", onKey); back.remove(); if (opener && opener.focus) opener.focus(); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(back);
    const first = $("input:not([type=hidden]):not([type=file]), select, textarea, button", back);
    if (first) first.focus();
    return { el: back, close };
  }
  function confirmDialog(opts) {
    return new Promise((resolve) => {
      const m = modal({
        title: opts.title,
        html: "<p>" + esc(opts.message) + '</p><div class="modal-actions"><button type="button" class="btn btn--ghost" data-act="no">Cancel</button><button type="button" class="btn ' + (opts.danger ? "btn--danger" : "btn--dark") + '" data-act="yes">' + esc(opts.confirmLabel || "Confirm") + "</button></div>",
      });
      m.el.addEventListener("click", (e) => {
        const act = e.target.closest("[data-act]");
        if (act) { m.close(); resolve(act.dataset.act === "yes"); }
      });
      m.el.addEventListener("mousedown", (e) => { if (e.target === m.el) resolve(false); });
      $('[data-act="no"]', m.el).focus();
    });
  }

  /* ---------- chrome: header + footer ---------- */
  const NAV = {
    CUSTOMER: [["restaurants", "restaurants.html", "Restaurants"], ["dashboard", "dashboard.html", "Dashboard"], ["orders", "orders.html", "Orders"], ["cart", "cart.html", "Cart"], ["profile", "profile.html", "Profile"]],
    RESTAURANT_OWNER: [["owner-orders", "owner-orders.html", "Orders"], ["owner", "owner-dashboard.html", "My restaurants"], ["owner-reviews", "owner-reviews.html", "Reviews"], ["owner-refunds", "owner-refunds.html", "Refunds"], ["profile", "profile.html", "Profile"]],
    DELIVERY_PARTNER: [["delivery", "delivery-dashboard.html", "Dashboard"], ["delivery-assigned", "delivery-assigned.html", "Assigned"], ["delivery-active", "delivery-active.html", "Active"], ["delivery-history", "delivery-history.html", "History"], ["profile", "profile.html", "Profile"]],
    ADMIN: [["restaurants", "restaurants.html", "Restaurants"], ["profile", "profile.html", "Profile"]],
  };
  const BELL = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg>';

  function renderChrome(active, opts) {
    opts = opts || {};
    const user = CB.auth.getUser();
    const links = user ? NAV[user.role] || NAV.ADMIN : [["restaurants", "restaurants.html", "Restaurants"], ["login", "login.html", "Log in"]];
    let right;
    if (user) {
      const av = user.profile_picture_url
        ? '<img class="avatar" src="' + esc(assetUrl(user.profile_picture_url)) + '" alt="">'
        : '<span class="avatar" aria-hidden="true">' + esc(initials(user.full_name)) + "</span>";
      right = '<li><a class="bell" href="notifications.html" aria-label="Notifications"' + (active === "notifications" ? ' aria-current="page"' : "") + ">" + BELL + '<span class="badge-count" id="bell-count" hidden></span></a></li>' +
        '<li class="nav-user">' + av + '<button type="button" class="link" id="logout-btn">Log out</button></li>';
    } else {
      right = '<li><a class="btn btn--primary btn--sm" href="register.html">Sign up</a></li>';
    }
    const items = links.map(([id, href, label]) =>
      '<li><a href="' + href + '"' + (id === active ? ' aria-current="page"' : "") + ">" + label +
      (id === "cart" ? '<span class="badge-count" id="cart-count" hidden></span>' : "") + "</a></li>").join("");

    const main = $("main");
    if (main && !main.id) { main.id = "main"; main.tabIndex = -1; }
    if (main && !$(".skip-link")) document.body.insertAdjacentHTML("afterbegin", '<a class="skip-link" href="#main">Skip to content</a>');
    const header = $("#site-header");
    if (header) {
      header.className = "site-header" + (opts.dark ? " site-header--dark" : "");
      header.innerHTML = '<div class="container nav"><a class="brand" href="index.html"><img src="assets/logo.svg" alt="">CampusBite</a>' +
        '<button type="button" class="nav-toggle" aria-label="Menu" aria-expanded="false" aria-controls="nav-links"><span></span><span></span><span></span></button>' +
        '<ul class="nav-links" id="nav-links">' + items + right + "</ul></div>";
      const toggle = $(".nav-toggle", header);
      toggle.addEventListener("click", () => {
        const open = header.classList.toggle("nav-open");
        toggle.setAttribute("aria-expanded", String(open));
      });
      const lo = $("#logout-btn", header);
      if (lo) lo.addEventListener("click", () => CB.auth.logout());
    }
    const footer = $("#site-footer");
    if (footer) {
      footer.className = "site-footer";
      footer.innerHTML = '<div class="container row row--between"><a class="brand" href="index.html"><img src="assets/logo.svg" alt="">CampusBite</a><span>Good food, close to class.</span></div>';
    }
    // Messages queued before a redirect (e.g. "that page isn't available for your account")
    try {
      const flash = JSON.parse(sessionStorage.getItem("campusbite.flash") || "null");
      if (flash) { sessionStorage.removeItem("campusbite.flash"); toast(flash.msg, flash.type); }
    } catch (e) { /* ignore */ }
    if (CB.shop && user) { CB.shop.refreshBadges(); CB.shop.startPolling(); }
  }

  /* ---------- cards ---------- */
  function restaurantCard(r) {
    const open = r.is_open;
    return '<a class="r-card" href="restaurant.html?id=' + r.id + '"><div class="media">' + mediaHtml(r.image_url, r.name, r.cuisine_type) + "</div>" +
      "<div class=\"r-card__body\"><h3>" + esc(r.name) + '</h3><p class="meta">' + esc(r.cuisine_type) + " &middot; " + r.item_count + (r.item_count === 1 ? " dish" : " dishes") + "</p>" +
      '<div class="r-card__foot"><span class="badge ' + (open ? "badge--open" : "badge--closed") + '">' + (open ? "Open" : "Closed") + "</span>" +
      (r.rating_count ? '<span class="stars" aria-label="Rated ' + r.rating_avg + ' out of 5">★ ' + r.rating_avg.toFixed(1) + ' <span class="muted">(' + r.rating_count + ")</span></span>" : "") +
      "<span>" + esc(hoursText(r)) + "</span></div></div></a>";
  }
  function addButton(d, sold, opts) {
    const user = CB.auth.getUser();
    if (sold || opts.addButton === false || (user && user.role !== "CUSTOMER")) return "";
    return '<button type="button" class="btn btn--primary btn--sm add-btn" data-add="' + d.id + '" aria-label="Add ' + esc(d.name) + ' to cart">Add</button>';
  }
  function dishCard(d, opts) {
    opts = opts || {};
    const sold = !d.is_available;
    return '<article class="dish' + (sold ? " is-soldout" : "") + '"><div class="media">' + mediaHtml(d.image_url, d.name, d.category_name || d.restaurant_name) +
      (sold ? '<span class="badge badge--soldout">Sold out</span>' : "") + "</div>" +
      '<div class="dish__body"><div class="dish__title"><span class="diet ' + (d.is_vegetarian ? "diet--veg" : "diet--nonveg") + '" role="img" aria-label="' + (d.is_vegetarian ? "Vegetarian" : "Non-vegetarian") + '"></span><h3>' + esc(d.name) + "</h3></div>" +
      (d.description ? '<p class="dish__desc">' + esc(d.description) + "</p>" : "") +
      (opts.showRestaurant ? '<a class="dish__rest" href="restaurant.html?id=' + d.restaurant_id + '">' + esc(d.restaurant_name) + "</a>" : "") +
      '<div class="dish__foot"><span class="price">' + money(d.price) + "</span>" +
      (d.category_name && !opts.showRestaurant ? '<span class="tag">' + esc(d.category_name) + "</span>" : "") +
      (d.prep_time_minutes ? '<span class="tag">' + d.prep_time_minutes + " min</span>" : "") + addButton(d, sold, opts) + "</div></div></article>";
  }
  const skeletons = (n) => Array.from({ length: n }, () => '<div class="skeleton" aria-hidden="true"></div>').join("");
  const emptyState = (emoji, title, text, action) =>
    '<div class="empty"><span class="emoji" aria-hidden="true">' + emoji + "</span><h3>" + esc(title) + "</h3><p>" + esc(text) + "</p>" + (action || "") + "</div>";

  function renderPagination(el, page, pages, onChange) {
    if (!el) return;
    if (pages <= 1) { el.innerHTML = ""; return; }
    const nums = new Set([1, pages, page - 1, page, page + 1]);
    const list = [...nums].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
    let html = '<button type="button" data-p="' + (page - 1) + '"' + (page === 1 ? " disabled" : "") + ' aria-label="Previous page">‹</button>';
    list.forEach((n, i) => {
      if (i && n - list[i - 1] > 1) html += '<span class="gap">…</span>';
      html += '<button type="button" data-p="' + n + '"' + (n === page ? ' aria-current="page"' : "") + ">" + n + "</button>";
    });
    html += '<button type="button" data-p="' + (page + 1) + '"' + (page === pages ? " disabled" : "") + ' aria-label="Next page">›</button>';
    el.innerHTML = html;
    el.onclick = (e) => { const b = e.target.closest("button[data-p]"); if (b && !b.disabled) onChange(Number(b.dataset.p)); };
  }


  /* ---------- Part 2 helpers ---------- */
  const STATUS = {
    PENDING: ["Pending", "wait"], ACCEPTED: ["Accepted", "progress"], PREPARING: ["Preparing", "progress"],
    READY_FOR_PICKUP: ["Ready for pickup", "transit"], OUT_FOR_DELIVERY: ["Out for delivery", "transit"], DELIVERED: ["Delivered", "done"],
    REJECTED: ["Rejected", "bad"], CANCELLED: ["Cancelled", "bad"], REFUND_REQUESTED: ["Refund requested", "wait"], REFUNDED: ["Refunded", "muted"],
  };
  const PAYMENT = { PENDING: "Awaiting payment", SUCCESS: "Paid", FAILED: "Payment failed", REFUNDED: "Refunded" };
  const statusLabel = (s) => (STATUS[s] || [s])[0];
  function statusBadge(order) {
    const s = typeof order === "string" ? order : order.status;
    let [label, kind] = STATUS[s] || [s, "muted"];
    // an unpaid PENDING order is waiting for the customer, not for the restaurant
    if (typeof order !== "string" && s === "PENDING" && order.payment_status && order.payment_status !== "SUCCESS") {
      label = order.payment_status === "FAILED" ? "Payment failed" : "Awaiting payment";
      kind = order.payment_status === "FAILED" ? "bad" : "wait";
    }
    return '<span class="status status--' + kind + '">' + esc(label) + "</span>";
  }
  const fmtDateTime = (iso) => !iso ? "" : new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  const fmtDate = (iso) => !iso ? "" : new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  const stars = (n) => '<span class="stars" role="img" aria-label="' + n + ' out of 5 stars">' + "★".repeat(n) + '<span class="off">' + "★".repeat(5 - n) + "</span></span>";
  function subnav(active, items) {
    return '<nav class="subnav" aria-label="Account sections">' + items.map(([id, href, label]) =>
      '<a href="' + href + '"' + (id === active ? ' aria-current="page"' : "") + ">" + label + "</a>").join("") + "</nav>";
  }
  const CUSTOMER_SUBNAV = [["orders", "orders.html", "My orders"], ["insights", "insights.html", "My insights"], ["reviews", "reviews.html", "My reviews"], ["refunds", "refunds.html", "Refund requests"], ["addresses", "addresses.html", "Addresses"]];

  /** Ask for a reason in a modal. Resolves to the text, or null if cancelled. */
  function reasonDialog(opts) {
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      const m = modal({
        title: opts.title,
        html: '<form id="reason-form" novalidate><p class="form-error" role="alert"></p>' + (opts.intro ? "<p>" + esc(opts.intro) + "</p>" : "") +
          '<div class="field"><label for="reason-text">' + esc(opts.label || "Reason") + '</label><textarea class="textarea" id="reason-text" name="reason" maxlength="' + (opts.max || 300) + '"' + (opts.required ? " required" : "") + ' placeholder="' + esc(opts.placeholder || "") + '"></textarea></div>' +
          '<div class="modal-actions"><button type="button" class="btn btn--ghost" data-close>' + esc(opts.cancelLabel || "Cancel") + '</button><button type="submit" class="btn ' + (opts.danger ? "btn--danger" : "btn--dark") + '">' + esc(opts.confirmLabel || "Confirm") + "</button></div></form>",
      });
      const f = $("#reason-form", m.el);
      $("#reason-text", m.el).focus();
      $("[data-close]", m.el).addEventListener("click", () => { m.close(); finish(null); });
      m.el.addEventListener("mousedown", (e) => { if (e.target === m.el) finish(null); });
      f.addEventListener("submit", (e) => {
        e.preventDefault();
        const v = f.elements.reason.value.trim();
        if (opts.required && v.length < (opts.min || 1)) { $(".form-error", f).textContent = opts.requiredMessage || "Please enter a reason."; return; }
        m.close(); finish(v);
      });
    });
  }

  /** Call fn now and every `ms` while the tab is visible. Returns a stop function. */
  function poll(fn, ms) {
    const t = setInterval(() => { if (!document.hidden) fn(); }, ms);
    return () => clearInterval(t);
  }

  /** One order as a card (customer + owner lists). */
  function orderCard(o, opts) {
    opts = opts || {};
    const href = (opts.href || "order.html?id=") + o.id;
    const who = opts.showCustomer ? "Customer: " + esc(o.customer_name) : esc(o.restaurant_name);
    return '<a class="order-card' + (opts.highlight ? " is-new" : "") + '" href="' + href + '"><div><h3>' + who + '</h3><p class="meta">' + esc(o.order_number) + " &middot; " + fmtDateTime(o.created_at) + "</p>" +
      '<p class="meta">' + esc(o.items_text) + '</p></div><div class="right">' + statusBadge(o) + '<span class="amount">' + money(o.total_amount) + "</span></div></a>";
  }

  /** A delivery (partner view): pickup + drop-off at a glance, with the server-approved action buttons. */
  function deliveryCard(d) {
    const items = d.items.slice(0, 3).map((i) => i.quantity + "× " + i.name).join(", ") + (d.items.length > 3 ? " +" + (d.items.length - 3) + " more" : "");
    return '<article class="order-card" data-id="' + d.order_id + '"><div><h3><a href="delivery-order.html?id=' + d.order_id + '">Order ' + esc(d.order_number) + "</a></h3>" +
      '<p class="meta"><strong>Pickup:</strong> ' + esc(d.restaurant_name) + " &middot; " + esc(d.restaurant_address) + "</p>" +
      '<p class="meta"><strong>Drop-off:</strong> ' + esc(d.customer_name) + " &middot; " + esc(d.customer_address) + "</p><p class=\"meta\">" + esc(items) + "</p></div>" +
      '<div class="right">' + statusBadge(d.status) + '<span class="amount">' + money(d.total_amount) + "</span>" + (d.accepted ? '<span class="tag">Accepted</span>' : "") + "</div>" +
      '<div class="quick">' + (CB.ops ? CB.ops.buttons(d.actions, true) : "") + '<a class="btn btn--ghost btn--sm" href="delivery-order.html?id=' + d.order_id + '">Details</a></div></article>';
  }

  CB.ui = { esc, $, $$, assetUrl, money, fmtTime, hoursText, initials, debounce, params, placeholder, mediaHtml, toast, apiMessage,
    setBusy, clearFormErrors, showFormError, modal, confirm: confirmDialog, renderChrome, restaurantCard, dishCard, skeletons, emptyState, renderPagination,
    statusBadge, statusLabel, PAYMENT, fmtDateTime, fmtDate, stars, subnav, CUSTOMER_SUBNAV, reasonDialog, poll, orderCard, deliveryCard };

  // Show/hide password buttons (event delegation so it works for any form)
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-toggle-pw]");
    if (!b) return;
    const input = b.parentElement.querySelector("input");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    b.textContent = show ? "Hide" : "Show";
    b.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
})();
