/* Part 2 browser integration tests: customer -> restaurant owner -> delivery partner, in real Chromium,
   against the live FastAPI backend and PostgreSQL. Prereqs as e2e.mjs. Run: node e2e-part2.mjs */
import { chromium } from "playwright-core";
import chromiumBin from "@sparticuz/chromium";
import fs from "node:fs";

const FE = process.env.FE_URL || "http://localhost:5500";
const API = process.env.API_URL || "http://localhost:8000";
const SHOTS = process.env.SHOTS_DIR || "./screenshots";
fs.mkdirSync(SHOTS, { recursive: true });

let passed = 0; const failures = [];
const check = (c, m) => { if (c) { passed++; console.log("  ✓", m); } else { failures.push(m); console.log("  ✗ FAIL:", m); } };
async function step(name, fn) { console.log("\n▶", name); try { await fn(); } catch (e) { failures.push(name + " → " + e.message.split("\n")[0]); console.log("  ✗ ERROR:", e.message.split("\n")[0]); } }

const run = Date.now().toString(36), PW = "Passw0rd!x";
const api = async (method, path, { token, body } = {}) => {
  const r = await fetch(API + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) }, body: body ? JSON.stringify(body) : undefined });
  let j = null; try { j = await r.json(); } catch {}
  return { status: r.status, body: j };
};
const register = async (role, name) => {
  const r = await api("POST", "/auth/register", { body: { email: `${role.toLowerCase()}.${name}.${run}@campus.edu`, password: PW, full_name: `${name} ${role === "CUSTOMER" ? "Gupta" : role === "RESTAURANT_OWNER" ? "Verma" : "Singh"}`, role } });
  if (r.status !== 201) throw new Error("register failed " + JSON.stringify(r.body));
  return { token: r.body.access_token, user: r.body.user, email: r.body.user.email };
};

const browser = await chromium.launch({ executablePath: await chromiumBin.executablePath(), args: chromiumBin.args.filter((a) => !["--single-process", "--no-zygote"].includes(a)), headless: true });
const problems = [];
async function ctxFor(acc, viewport = { width: 1280, height: 900 }) {
  const ctx = await browser.newContext({ viewport });
  if (acc) await ctx.addInitScript((s) => { try { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("campusbite.session", JSON.stringify(s)); sessionStorage.setItem("seeded", "1"); } } catch (e) {} },
    { token: acc.token, user: acc.user, expires_at: Date.now() + 3600e3 });
  ctx.on("page", (p) => {
    p.on("pageerror", (e) => problems.push("pageerror: " + e.message));
    p.on("console", (m) => { const t = m.text();
      if (m.type() === "error" && !/fonts\.(googleapis|gstatic)|ERR_(NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|CONNECTION)|Failed to load resource/.test(t)) problems.push("console: " + t);
      if (/Content Security Policy|Refused to/i.test(t)) problems.push("CSP: " + t); });
  });
  return ctx;
}
const toast = (page, text) => page.locator("#toasts .toast", { hasText: text }).first().waitFor({ timeout: 6000 });
const idFromUrl = (page, key = "id") => Number(new URL(page.url()).searchParams.get(key));
const money = (n) => "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 });

/* ---------------- fixtures via API ---------------- */
const owner = await register("RESTAURANT_OWNER", "Asha");
const owner2 = await register("RESTAURANT_OWNER", "Other");
const customer = await register("CUSTOMER", "Rohan");
const partner = await register("DELIVERY_PARTNER", "Dev");
const R = (await api("POST", "/restaurants", { token: owner.token, body: { name: `Flow Kitchen ${run}`, cuisine_type: "North Indian", address: "Block C, Campus Road", phone: "+91 11 2345 6789", opening_time: "08:00", closing_time: "23:00" } })).body;
const R2 = (await api("POST", "/restaurants", { token: owner2.token, body: { name: `Other Eats ${run}`, cuisine_type: "Italian", address: "Library Lawn" } })).body;
const item = async (rid, tok, name, price) => (await api("POST", "/menu", { token: tok, body: { restaurant_id: rid, name, price: String(price), is_vegetarian: true } })).body;
const burger = await item(R.id, owner.token, "Burger", 100), fries = await item(R.id, owner.token, "Fries", 50), pizza = await item(R2.id, owner2.token, "Margherita Pizza", 300);
let orderId, order2Id, order3Id;

await step("Anonymous visitors are sent to login when adding to cart", async () => {
  const ctx = await ctxFor(null); const page = await ctx.newPage();
  await page.goto(`${FE}/restaurant.html?id=${R.id}`);
  await page.locator(".dish", { hasText: "Burger" }).locator("[data-add]").click();
  await page.waitForURL(/login\.html\?next=restaurant\.html/);
  check(true, "add-to-cart as anonymous redirects to login with ?next=");
  await page.goto(FE + "/cart.html"); await page.waitForURL(/login\.html\?next=cart\.html/);
  check(true, "cart page requires login");
  await ctx.close();
});

const cctx = await ctxFor(customer); const cpage = await cctx.newPage();
await step("Cart: add, stepper, remove, totals, single-restaurant rule", async () => {
  await cpage.goto(`${FE}/restaurant.html?id=${R.id}`);
  await cpage.locator(".dish", { hasText: "Burger" }).locator("[data-add]").click();
  await toast(cpage, "Added Burger");
  await cpage.locator(".dish", { hasText: "Burger" }).locator("[data-add]").click();
  await cpage.waitForFunction(() => document.querySelector("#cart-count")?.textContent === "2");
  check(true, "nav cart badge counts 2 items");
  await cpage.locator(".dish", { hasText: "Fries" }).locator("[data-add]").click();
  await cpage.waitForFunction(() => document.querySelector("#cart-count")?.textContent === "3");

  // another restaurant: confirm dialog; cancel keeps the cart
  await cpage.goto(`${FE}/restaurant.html?id=${R2.id}`);
  await cpage.locator(".dish", { hasText: "Margherita" }).locator("[data-add]").click();
  await cpage.locator(".modal", { hasText: "Start a new cart?" }).waitFor();
  check((await cpage.textContent(".modal")).includes(`Flow Kitchen ${run}`), "conflict dialog names the current restaurant");
  await cpage.click('.modal [data-act="no"]');
  check(await cpage.textContent("#cart-count") === "3", "cancelling keeps the existing cart");

  await cpage.goto(FE + "/cart.html");
  await cpage.locator(".cart-line").first().waitFor();
  check(await cpage.locator(".cart-line").count() === 2, "cart lists both items");
  const total = () => cpage.textContent(".summary dd.total");
  check(await total() === money(282.5), `total = ${money(282.5)} (250 + 20 delivery + 12.50 GST)`);
  await cpage.locator('.cart-line:has-text("Fries") [data-delta="1"]').click();
  await cpage.waitForFunction((t) => document.querySelector(".summary dd.total")?.textContent === t, money(335));
  check(true, "increasing Fries to 2 recalculates: 300 + 20 delivery + 15 GST = " + money(335));
  await cpage.locator('.cart-line:has-text("Fries") [data-delta="-1"]').click();
  await cpage.waitForFunction((t) => document.querySelector(".summary dd.total")?.textContent === t, money(282.5));
  check(true, "decreasing returns the total to " + money(282.5));
  await cpage.locator('.cart-line:has-text("Fries") [data-remove]').click();
  await cpage.waitForFunction(() => document.querySelectorAll(".cart-line").length === 1);
  check(await total() === money(230), "removing Fries leaves 2 burgers: 200 + 20 + 10 = " + money(230));
  await cpage.screenshot({ path: `${SHOTS}/p2-01-cart.png` });

  // owner marks an item unavailable after it's carted -> cart blocks checkout
  await cpage.goto(`${FE}/restaurant.html?id=${R.id}`);
  await cpage.locator(".dish", { hasText: "Fries" }).locator("[data-add]").click();
  await cpage.waitForFunction(() => document.querySelector("#cart-count")?.textContent === "3");
  await api("PATCH", `/menu/${fries.id}/availability`, { token: owner.token, body: { is_available: false } });
  await cpage.goto(FE + "/cart.html"); await cpage.locator(".warn").waitFor();
  check(await cpage.locator("button:has-text('Proceed to checkout')").isDisabled(), "unavailable item shows a warning and disables checkout");
  await cpage.goto(`${FE}/restaurant.html?id=${R.id}`);
  check(await cpage.locator(".dish", { hasText: "Fries" }).locator("[data-add]").count() === 0, "sold-out dish has no Add button");
  await api("PATCH", `/menu/${fries.id}/availability`, { token: owner.token, body: { is_available: true } });
  await cpage.goto(FE + "/cart.html"); await cpage.locator(".cart-line").first().waitFor();
  check(await cpage.locator("a:has-text('Proceed to checkout')").isVisible(), "checkout re-enabled once the item is back");
});

await step("Checkout: add an address (with server validation), place the order", async () => {
  await cpage.click("a:has-text('Proceed to checkout')");
  await cpage.waitForURL("**/checkout.html");
  await cpage.locator("#addr-box .empty").waitFor();
  check(true, "first-time customer sees the empty address state");
  await cpage.click('#addr-box [data-act="add"]');
  await cpage.fill("#a-label", "Hostel"); await cpage.fill("#a-line", "Block C, Room 214, Campus Road");
  await cpage.fill("#a-phone", "not-a-phone");
  await cpage.click(".modal button[type=submit]");
  await cpage.locator(".modal .field-error").waitFor();
  check(true, "invalid phone rejected by the API and shown next to the field");
  await cpage.fill("#a-phone", "+91 98765 43210"); await cpage.fill("#a-land", "Near the library");
  await cpage.click(".modal button[type=submit]");
  await cpage.locator("#addr-box .choice", { hasText: "Block C" }).waitFor();
  check(await cpage.locator('#addr-box input[name=address]').isChecked(), "new address is selected automatically");
  check(await cpage.locator("#addr-box .badge--role", { hasText: "Default" }).count() === 1, "first address becomes the default");
  await cpage.fill("#notes", "<img src=x onerror=window.__xss=1> no onions please");
  await cpage.screenshot({ path: `${SHOTS}/p2-02-checkout.png` });
  await cpage.click("#place");
  await cpage.waitForURL(/payment\.html\?order=\d+/);
  orderId = idFromUrl(cpage, "order");
  check(orderId > 0, `order ${orderId} placed; cart emptied`);
  check((await api("GET", "/cart", { token: customer.token })).body.items.length === 0, "cart is empty after placing the order");
});

await step("Dummy payment: failure, retry, success", async () => {
  await cpage.locator(".testmode").waitFor();
  check(true, "payment page is clearly labelled test mode");
  check((await cpage.textContent(".summary .total + dd, .summary dd.total")) === money(282.5), "payment page shows the server-computed total");
  await cpage.check("input[name=outcome][value=FAILURE]");
  await cpage.click("#pay-form button[type=submit]");
  await cpage.locator(".banner--bad", { hasText: "Payment failed" }).waitFor();
  check(true, "simulated failure shows a failed-payment panel");
  check((await api("GET", `/orders/${orderId}`, { token: customer.token })).body.payment_status === "FAILED", "backend recorded payment_status FAILED");
  const ownerSees = await api("GET", `/orders/${orderId}`, { token: owner.token });
  check(ownerSees.status === 404, "restaurant cannot see the unpaid order");
  await cpage.click("#retry");
  await cpage.locator(".banner--bad", { hasText: "last payment attempt failed" }).waitFor();
  await cpage.check("input[name=method][value=CARD]");
  await cpage.click("#pay-form button[type=submit]");
  await cpage.locator(".banner--ok", { hasText: "Payment successful" }).waitFor();
  check((await cpage.textContent(".banner--ok")).includes("DUMMY-"), "success shows a transaction reference");
  check((await api("GET", `/orders/${orderId}`, { token: owner.token })).status === 200, "after payment the order is visible to the restaurant");
  await cpage.screenshot({ path: `${SHOTS}/p2-03-payment-success.png` });
  await cpage.click("a:has-text('Track your order')");
  await cpage.waitForURL(/order\.html\?id=\d+/);
  await cpage.locator(".track").waitFor();
  check(await cpage.locator(".track li.current strong").textContent() === "Order placed", "tracking shows the order as placed");
  check((await cpage.textContent(".track")).includes("waiting for the restaurant to accept"), "tracking explains it is waiting for the restaurant");
  check(await cpage.locator('[data-act="cancel"]').count() === 1, "customer can still cancel a pending order");
});

/* ---------------- restaurant owner ---------------- */
const octx = await ctxFor(owner); const opage = await octx.newPage();
await step("Owner: incoming orders, stats, accept, prepare, ready, assign partner", async () => {
  await opage.goto(FE + "/owner-orders.html");
  await opage.locator("#list .order-card").first().waitFor();
  check((await opage.textContent("#stats")).includes("Waiting for you"), "stats row is shown");
  check(await opage.locator("#stats .stat--alert .num").first().textContent() === "1", "'Waiting for you' stat shows 1");
  check((await opage.textContent("#list .order-card")).includes("Rohan"), "incoming card shows the customer");
  await opage.screenshot({ path: `${SHOTS}/p2-04-owner-orders.png` });
  await opage.click('#list [data-op="accept"]');
  await toast(opage, "Order accepted");
  await opage.locator("#list .empty", { hasText: "No orders waiting" }).waitFor();
  check(true, "accepted order leaves the Incoming tab");
  await opage.click('[data-tab="all"]');
  await opage.locator("#list .order-card .status", { hasText: "Accepted" }).waitFor();
  check(true, "All orders tab shows it as Accepted");
  await opage.selectOption("#f-status", "ACCEPTED");
  await opage.waitForFunction(() => document.querySelector("#count").textContent.startsWith("1 order"));
  await opage.selectOption("#f-status", "DELIVERED");
  await opage.locator("#list .empty").waitFor();
  check(true, "status filter works");
  await opage.selectOption("#f-status", ""); await opage.fill("#f-from", "2999-01-01");
  await opage.locator("#list .empty").waitFor();
  check(true, "date filter works (future start date -> nothing)");
  await opage.click("#f-clear");

  await opage.click("#list a:has-text('Rohan')");
  await opage.waitForURL(/owner-order\.html\?id=\d+/);
  await opage.locator(".detail-grid").waitFor();
  check((await opage.textContent("body")).includes("<img src=x onerror=window.__xss=1> no onions please"), "customer notes are shown as escaped text");
  check(await opage.evaluate(() => window.__xss) === undefined, "no script executed from customer notes");
  check(await opage.locator('[data-op="accept"]').count() === 0 && await opage.locator('[data-op="prepare"]').count() === 1, "only the valid next action is offered");
  await opage.click('[data-op="prepare"]'); await toast(opage, "preparing");
  await opage.locator('[data-op="ready"]').waitFor();
  await opage.click('[data-op="ready"]'); await toast(opage, "ready for pickup");
  await opage.locator('[data-op="assign"]').click();
  await opage.locator("#assign-form").waitFor();
  check(await opage.locator("#assign-form .choice", { hasText: "Dev Singh" }).count() === 1, "assign dialog lists delivery partners with workload");
  await opage.click(`#assign-form input[value="${partner.user.id}"]`);
  await opage.click("#assign-form button[type=submit]");
  await toast(opage, "partner assigned");
  await opage.locator("dd", { hasText: "waiting to accept" }).waitFor();
  check(true, "order shows the assigned partner awaiting acceptance");
  await opage.screenshot({ path: `${SHOTS}/p2-05-owner-order.png`, fullPage: true });
});

/* ---------------- delivery partner ---------------- */
const pctx = await ctxFor(null); const ppage = await pctx.newPage();
await step("Delivery partner: login lands on delivery dashboard; accept, pick up, deliver", async () => {
  await ppage.goto(FE + "/login.html");
  await ppage.fill("#email", partner.email); await ppage.fill("#password", PW); await ppage.click("#login-form button[type=submit]");
  await ppage.waitForURL("**/delivery-dashboard.html");
  check(true, "delivery partner is sent to the delivery dashboard after login");
  check(await ppage.locator("#site-header .nav-links a", { hasText: "Assigned" }).count() === 1, "partner navigation shown");
  await ppage.locator("#assigned .order-card").waitFor();
  check((await ppage.textContent("#stats .stat--alert .num")) === "1", "dashboard shows 1 delivery waiting");
  const card = await ppage.textContent("#assigned .order-card");
  check(card.includes(`Flow Kitchen ${run}`) && card.includes("Rohan"), "card shows pickup restaurant and drop-off customer");
  await ppage.screenshot({ path: `${SHOTS}/p2-06-delivery-dashboard.png` });
  await ppage.click('#assigned [data-op="accept_delivery"]'); await toast(ppage, "Delivery accepted");
  await ppage.locator("#active .order-card").waitFor();
  check(await ppage.locator("#assigned .empty").count() === 1, "accepted delivery moves to Active");
  await ppage.click("#active a:has-text('Details')"); await ppage.waitForURL(/delivery-order\.html\?id=\d+/);
  await ppage.locator(".detail-grid").waitFor();
  const t = await ppage.textContent(".detail-grid");
  check(t.includes("Block C, Campus Road") && t.includes("+91 98765 43210") && t.includes("Room 214") && t.includes("Near the library"), "details show pickup address and customer's phone, address, landmark");
  check(await ppage.locator('[data-op="pickup"]').count() === 1 && await ppage.locator('[data-op="deliver"]').count() === 0, "only 'pick up' is offered while food is ready");
  await ppage.click('[data-op="pickup"]'); await toast(ppage, "On your way");
  await ppage.locator('[data-op="deliver"]').waitFor();
  await ppage.click('[data-op="deliver"]'); await toast(ppage, "delivered");
  await ppage.locator(".status", { hasText: "Delivered" }).first().waitFor();
  await ppage.screenshot({ path: `${SHOTS}/p2-07-delivery-detail.png` });
  await ppage.goto(FE + "/delivery-history.html");
  await ppage.locator("#list .order-card").waitFor();
  check(await ppage.locator("#list .order-card").count() === 1, "delivery history lists the completed delivery");
  await ppage.selectOption("#f-scope", "all"); await ppage.fill("#f-from", "2999-01-01");
  await ppage.locator("#list .empty").waitFor();
  check(true, "history date filter works");
  await ppage.click("#f-clear"); await ppage.locator("#list .order-card").waitFor();
  await ppage.goto(FE + "/delivery-active.html"); await ppage.locator("#list .empty").waitFor();
  check(true, "Active deliveries page is empty after delivery");
  await ppage.goto(FE + "/delivery-dashboard.html");
  await ppage.waitForFunction(() => document.querySelector("#stats")?.textContent.includes("Delivered today"));
  check((await ppage.textContent("#stats")).replace(/\s+/g, "").includes("1Deliveredtoday"), "stats show 1 delivered today");
});

/* ---------------- customer: tracking, notifications, review ---------------- */
await step("Customer: tracking timeline, notifications, review", async () => {
  await cpage.goto(`${FE}/order.html?id=${orderId}`);
  await cpage.locator(".track").waitFor();
  check(await cpage.locator(".track li.done").count() === 6, "all six tracking steps are complete");
  check((await cpage.textContent(".page-head")).includes("Delivered"), "status badge shows Delivered");
  check((await cpage.textContent(".detail-grid")).includes("Dev Singh"), "customer sees who delivered the order");
  await cpage.screenshot({ path: `${SHOTS}/p2-08-order-tracking.png`, fullPage: true });

  await cpage.waitForFunction(() => { const b = document.querySelector("#bell-count"); return b && !b.hidden && Number(b.textContent) >= 8; });
  check(true, "bell shows the unread notification count");
  await cpage.click("a.bell"); await cpage.waitForURL("**/notifications.html");
  await cpage.locator(".notif").first().waitFor();
  const titles = await cpage.locator(".notif h3").allTextContents();
  for (const t of ["Order placed", "Payment successful", "Order accepted", "Preparing your food", "Order ready for pickup", "Delivery partner assigned", "Out for delivery", "Order delivered"])
    check(titles.some((x) => x.includes(t)), `notification generated: ${t}`);
  await cpage.screenshot({ path: `${SHOTS}/p2-09-notifications.png` });
  await cpage.click("#read-all"); await toast(cpage, "marked as read");
  await cpage.waitForFunction(() => document.querySelector("#bell-count").hidden);
  check(true, "mark all as read clears the bell badge");
  await cpage.check("#unread-only"); await cpage.locator(".empty", { hasText: "all caught up" }).waitFor();
  check(true, "unread-only filter shows the empty state");

  await cpage.goto(`${FE}/order.html?id=${orderId}`);
  await cpage.locator("#review-form").waitFor();
  await cpage.click("#review-form button[type=submit]");
  check((await cpage.textContent("#review-form .form-error")).includes("star rating"), "submitting without a rating is blocked");
  await cpage.click('label[for="star4"]'); await cpage.fill("#comment", "Tasty burgers, a bit slow <b>bold?</b>");
  await cpage.click("#review-form button[type=submit]");
  await toast(cpage, "Thanks for your review");
  await cpage.locator(".panel:has-text('Your review') .stars").waitFor();
  check(await cpage.locator("#review-form").count() === 0, "review form disappears after submitting (no duplicates)");
  const dup = await api("POST", "/reviews", { token: customer.token, body: { order_id: orderId, rating: 1 } });
  check(dup.status === 409, "API rejects a duplicate review (409)");
  await cpage.goto(FE + "/reviews.html"); await cpage.locator(".review-card").waitFor();
  check((await cpage.textContent(".review-card")).includes("a bit slow <b>bold?</b>"), "My reviews lists it (HTML escaped)");
  check(await cpage.locator("#todo .order-card").count() === 0, "nothing left waiting for a review");
  await cpage.goto(`${FE}/restaurant.html?id=${R.id}`);
  await cpage.locator("#reviews-section:not([hidden]) .review-card").waitFor();
  check((await cpage.textContent(".rest-hero")).includes("4.0"), "restaurant page shows the 4.0 average");
  check((await cpage.textContent("#review-list")).includes("Rohan G."), "public review shows a masked reviewer name");
  await cpage.screenshot({ path: `${SHOTS}/p2-10-restaurant-reviews.png`, fullPage: true });
  await cpage.goto(FE + "/restaurants.html"); await cpage.locator(".r-card", { hasText: `Flow Kitchen ${run}` }).waitFor();
  check((await cpage.locator(".r-card", { hasText: `Flow Kitchen ${run}` }).textContent()).includes("4.0"), "restaurant card shows its rating");

  await opage.goto(FE + "/owner-reviews.html"); await opage.locator("#summary .score").waitFor();
  check((await opage.textContent("#summary .score")) === "4.0", "owner sees the 4.0 average");
  check((await opage.textContent("#list")).includes("Tasty burgers"), "owner sees the review text");
  await opage.selectOption("#f-rating", "5"); await opage.locator("#list .empty").waitFor();
  check(true, "owner can filter reviews by rating");
  await opage.screenshot({ path: `${SHOTS}/p2-11-owner-reviews.png` });
});

/* ---------------- refunds ---------------- */
async function placeAndDeliver() {
  await api("POST", "/cart/items", { token: customer.token, body: { menu_item_id: burger.id, quantity: 1 } });
  const addr = (await api("GET", "/addresses", { token: customer.token })).body[0];
  const o = (await api("POST", "/orders", { token: customer.token, body: { address_id: addr.id } })).body;
  await api("POST", `/payments/orders/${o.id}/pay`, { token: customer.token, body: { method: "UPI", outcome: "SUCCESS" } });
  for (const s of ["ACCEPTED", "PREPARING", "READY_FOR_PICKUP"]) await api("PATCH", `/orders/${o.id}/status`, { token: owner.token, body: { status: s } });
  await api("POST", `/orders/${o.id}/assign`, { token: owner.token, body: { delivery_partner_id: partner.user.id } });
  await api("POST", `/deliveries/${o.id}/accept`, { token: partner.token });
  for (const s of ["OUT_FOR_DELIVERY", "DELIVERED"]) await api("PATCH", `/deliveries/${o.id}/status`, { token: partner.token, body: { status: s } });
  return o.id;
}
await step("Refunds: request, owner approves; second request rejected with reason", async () => {
  order2Id = await placeAndDeliver();
  await cpage.goto(`${FE}/order.html?id=${order2Id}`);
  await cpage.click('[data-act="refund"]');
  await cpage.fill("#reason-text", "no"); await cpage.click("#reason-form button[type=submit]");
  check((await cpage.textContent("#reason-form .form-error")).includes("at least 5"), "short refund reason is blocked");
  await cpage.fill("#reason-text", "The burger arrived cold and squashed"); await cpage.click("#reason-form button[type=submit]");
  await toast(cpage, "Refund requested");
  await cpage.locator(".banner--wait", { hasText: "Refund requested" }).waitFor();
  check(true, "order shows 'Refund requested'");
  check(await cpage.locator('[data-act="refund"]').count() === 0, "cannot request a second refund");
  await cpage.goto(FE + "/refunds.html"); await cpage.locator(".review-card").waitFor();
  check((await cpage.textContent(".review-card")).includes("Waiting for the restaurant"), "customer sees refund status");

  await opage.goto(FE + "/owner-refunds.html"); await opage.locator(".review-card").waitFor();
  check((await opage.textContent(".review-card")).includes("arrived cold"), "owner sees the request and reason");
  await opage.screenshot({ path: `${SHOTS}/p2-12-owner-refunds.png` });
  await opage.click('[data-op="approve_refund"]'); await opage.click(".modal [data-act=yes]");
  await toast(opage, "Refund approved");
  await opage.locator(".empty", { hasText: "Nothing waiting" }).waitFor();
  await opage.click('[data-status="APPROVED"]'); await opage.locator(".review-card .status--done").waitFor();
  check(true, "approved refund moves to the Approved tab");
  await cpage.goto(`${FE}/order.html?id=${order2Id}`);
  await cpage.locator(".banner--ok", { hasText: "Refund approved" }).waitFor();
  const d = (await api("GET", `/orders/${order2Id}`, { token: customer.token })).body;
  check(d.status === "REFUNDED" && d.payment_status === "REFUNDED", "order status REFUNDED and payment status REFUNDED");
  check((await cpage.textContent(".summary")).includes("Refunded"), "customer sees payment as Refunded");

  order3Id = await placeAndDeliver();
  await api("POST", "/refunds", { token: customer.token, body: { order_id: order3Id, reason: "I changed my mind about the food" } });
  await opage.goto(FE + "/owner-refunds.html"); await opage.locator('[data-op="reject_refund"]').waitFor();
  await opage.click('[data-op="reject_refund"]');
  await opage.click("#reason-form button[type=submit]");
  check((await opage.textContent("#reason-form .form-error")).includes("at least 5"), "owner must give a rejection reason");
  await opage.fill("#reason-text", "Food matched the order; no fault found"); await opage.click("#reason-form button[type=submit]");
  await toast(opage, "Refund rejected");
  await cpage.goto(FE + "/refunds.html"); await cpage.locator(".review-card .status--bad").waitFor();
  check((await cpage.textContent("#list")).includes("no fault found"), "customer sees the owner's rejection reason");
  const d3 = (await api("GET", `/orders/${order3Id}`, { token: customer.token })).body;
  check(d3.status === "DELIVERED" && d3.payment_status === "SUCCESS", "rejected refund returns the order to DELIVERED, payment unchanged");
  check((await api("POST", "/refunds", { token: customer.token, body: { order_id: order3Id, reason: "Please reconsider this" } })).status === 409, "cannot re-request after rejection");
});

await step("Cancellation and rejection flows", async () => {
  await api("POST", "/cart/items", { token: customer.token, body: { menu_item_id: burger.id, quantity: 1 } });
  const addr = (await api("GET", "/addresses", { token: customer.token })).body[0];
  const o = (await api("POST", "/orders", { token: customer.token, body: { address_id: addr.id } })).body;
  await api("POST", `/payments/orders/${o.id}/pay`, { token: customer.token, body: { method: "WALLET", outcome: "SUCCESS" } });
  await cpage.goto(`${FE}/order.html?id=${o.id}`);
  await cpage.click('[data-act="cancel"]'); await cpage.fill("#reason-text", "Ordered by mistake");
  await cpage.click("#reason-form button[type=submit]"); await toast(cpage, "Order cancelled");
  await cpage.locator(".banner--bad", { hasText: "cancelled" }).waitFor();
  check((await cpage.textContent(".banner--bad")).includes("refunded"), "cancelled paid order is refunded automatically");
  check(await cpage.locator(".track li.done").count() === 1, "timeline stops at 'Order placed'");
  await opage.goto(FE + "/owner-orders.html"); await opage.click('[data-tab="all"]');
  await opage.locator("#list .order-card .status", { hasText: "Cancelled" }).first().waitFor();
  check(true, "owner sees the cancelled order in All orders");

  // owner rejects with a reason
  await api("POST", "/cart/items", { token: customer.token, body: { menu_item_id: burger.id, quantity: 2 } });
  const o2 = (await api("POST", "/orders", { token: customer.token, body: { address_id: addr.id } })).body;
  await api("POST", `/payments/orders/${o2.id}/pay`, { token: customer.token, body: { method: "UPI", outcome: "SUCCESS" } });
  await opage.goto(`${FE}/owner-order.html?id=${o2.id}`);
  await opage.click('[data-op="reject"]');
  await opage.fill("#reason-text", "Out of buns, sorry"); await opage.click("#reason-form button[type=submit]");
  await toast(opage, "Order rejected");
  await cpage.goto(`${FE}/order.html?id=${o2.id}`);
  await cpage.locator(".banner--bad", { hasText: "rejected" }).waitFor();
  check((await cpage.textContent(".banner--bad")).includes("Out of buns"), "customer sees the rejection reason");
  check((await cpage.textContent(".banner--bad")).includes("refunded"), "rejection refunds the payment");
});

await step("Customer order history filters", async () => {
  await cpage.goto(FE + "/orders.html"); await cpage.locator("#list .order-card").first().waitFor();
  check((await cpage.textContent("#count")).startsWith("5 orders"), "history lists all five orders");
  await cpage.selectOption("#f-status", "DELIVERED");
  await cpage.waitForFunction(() => document.querySelector("#count").textContent.startsWith("2 orders"));
  check(true, "status filter: Delivered -> 2");
  await cpage.selectOption("#f-status", "ACTIVE"); await cpage.locator("#list .empty").waitFor();
  check(true, "'In progress' filter has none");
  await cpage.selectOption("#f-status", ""); await cpage.fill("#f-q", "zzzz");
  await cpage.locator("#list .empty", { hasText: "No orders match" }).waitFor();
  await cpage.click("#f-clear"); await cpage.waitForFunction(() => document.querySelector("#count").textContent.startsWith("5 orders"));
  check(true, "clearing filters restores the list");
  await cpage.fill("#f-from", "2999-01-01"); await cpage.locator("#list .empty").waitFor();
  check(true, "date filter works");
  await cpage.click("#f-clear");
  await cpage.screenshot({ path: `${SHOTS}/p2-13-my-orders.png` });
});

await step("Role-based access in the browser", async () => {
  await cpage.goto(FE + "/owner-orders.html"); await cpage.waitForURL("**/dashboard.html"); await toast(cpage, "isn't available");
  check(true, "customer is bounced from owner pages");
  await cpage.goto(FE + "/delivery-dashboard.html"); await cpage.waitForURL("**/dashboard.html");
  check(true, "customer is bounced from delivery pages");
  await ppage.goto(FE + "/orders.html"); await ppage.waitForURL("**/delivery-dashboard.html");
  check(true, "delivery partner is bounced from customer orders");
  await ppage.goto(FE + "/cart.html"); await ppage.waitForURL("**/delivery-dashboard.html");
  await opage.goto(FE + "/cart.html"); await opage.waitForURL("**/owner-dashboard.html");
  check(true, "owner is bounced from the cart");
  await opage.goto(FE + "/delivery-order.html?id=" + orderId); await opage.waitForURL("**/owner-dashboard.html");
  // API-level: another owner and another customer cannot see the order
  const stranger = (await api("GET", `/orders/${orderId}`, { token: owner2.token })).status;
  const other = await register("CUSTOMER", "Mallory");
  check(stranger === 404 && (await api("GET", `/orders/${orderId}`, { token: other.token })).status === 404, "other owners/customers get 404 for this order");
  check((await api("PATCH", `/orders/${orderId}/status`, { token: customer.token, body: { status: "ACCEPTED" } })).status === 403, "customer cannot change restaurant-controlled status (403)");
  const octx2 = await ctxFor(owner2); const o2p = await octx2.newPage();
  await o2p.goto(`${FE}/owner-order.html?id=${orderId}`); await o2p.locator(".empty", { hasText: "not found" }).waitFor();
  check(true, "another restaurant's owner sees 'Order not found' in the UI");
  await octx2.close();
});

await step("Responsive layout (mobile 390px)", async () => {
  const ctx = await ctxFor(customer, { width: 390, height: 844 }); const p = await ctx.newPage();
  for (const [path, sel] of [[`/order.html?id=${orderId}`, ".track"], ["/orders.html", ".order-card"], ["/cart.html", ".empty"], ["/notifications.html", ".notif"]]) {
    await p.goto(FE + path); await p.locator(sel).first().waitFor();
    check(!(await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)), `${path.split("?")[0]} has no horizontal overflow at 390px`);
  }
  await p.goto(`${FE}/order.html?id=${orderId}`); await p.locator(".track").waitFor();
  await p.screenshot({ path: `${SHOTS}/p2-14-order-mobile.png`, fullPage: true });
  await ctx.close();
  const pc = await ctxFor(partner, { width: 390, height: 844 }); const pp = await pc.newPage();
  await pp.goto(FE + "/delivery-dashboard.html"); await pp.locator("#stats .stat").first().waitFor();
  check(!(await pp.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)), "delivery dashboard has no horizontal overflow at 390px");
  await pc.close();
});

check(problems.length === 0, "no JS errors or CSP violations on any page" + (problems.length ? ": " + problems.slice(0, 5).join(" | ") : ""));
await browser.close();
console.log(`\n==== ${passed} checks passed, ${failures.length} failed ====`);
failures.forEach((f) => console.log(" -", f));
process.exit(failures.length ? 1 : 0);
