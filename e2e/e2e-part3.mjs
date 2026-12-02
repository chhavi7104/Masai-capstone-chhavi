/* Part 3 browser tests, run against the production rehearsal (see run-part3.sh). */
import { chromium } from "playwright-core";
import chromiumBin from "@sparticuz/chromium";
import fs from "node:fs";
import { execSync } from "node:child_process";

const FE = process.env.FE_URL, API = process.env.API_URL, FAKE_DIR = process.env.FAKE_DIR, API_LOG = process.env.API_LOG;
const FAKE_SB = process.env.FAKE_SUPABASE_URL, DIST = process.env.DIST_DIR || "/tmp/campusbite-dist";
const SECRETS = (process.env.SECRETS_TO_CHECK || "").split(",").filter(Boolean);
const SHOTS = process.env.SHOTS_DIR || "./screenshots"; fs.mkdirSync(SHOTS, { recursive: true });
const IMG = "/tmp/e2e_food.png";

let passed = 0; const failures = [];
const check = (c, m) => { if (c) { passed++; console.log("  ✓", m); } else { failures.push(m); console.log("  ✗ FAIL:", m); } };
async function step(name, fn) { console.log("\n▶", name); try { await fn(); } catch (e) { failures.push(name + " → " + e.message.split("\n")[0]); console.log("  ✗ ERROR:", e.message.split("\n")[0]); } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const run = Date.now().toString(36), PW = "Passw0rd!x";
const tokens = [];
const api = async (method, path, { token, body, headers } = {}) => {
  const r = await fetch(API + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}), ...headers }, body: body ? JSON.stringify(body) : undefined });
  let j = null; try { j = await r.json(); } catch {}
  return { status: r.status, body: j, headers: r.headers };
};
const register = async (role, name) => {
  const r = await api("POST", "/auth/register", { body: { email: `${name}.${run}@campus.edu`, password: PW, full_name: `${name} ${role === "CUSTOMER" ? "Gupta" : role === "RESTAURANT_OWNER" ? "Verma" : "Singh"}`, role, phone: "+91 98765 43210" } });
  if (r.status !== 201) throw new Error("register failed " + JSON.stringify(r.body));
  tokens.push(r.body.access_token);
  return { token: r.body.access_token, user: r.body.user };
};
const setFake = (name, value) => fs.writeFileSync(`${FAKE_DIR}/${name}`, String(value));
const sql = (q) => execSync(`PGPASSWORD=${process.env.PGPASSWORD || "campusbite_pw"} psql -q -h localhost -U campusbite -d ${process.env.DB_NAME || "campusbite"} -c "${q}"`, { stdio: "pipe" });

const browser = await chromium.launch({ executablePath: await chromiumBin.executablePath(), args: chromiumBin.args.filter((a) => !["--single-process", "--no-zygote"].includes(a)), headless: true });
const problems = [];
async function ctxFor(acc, viewport = { width: 1280, height: 900 }) {
  const ctx = await browser.newContext({ viewport });
  await ctx.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.abort()); // external fonts are unreachable in CI/sandbox and would stall page loads
  if (acc) await ctx.addInitScript((s) => { try { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("campusbite.session", JSON.stringify(s)); sessionStorage.setItem("seeded", "1"); } } catch (e) {} }, { token: acc.token, user: acc.user, expires_at: Date.now() + 3600e3 });
  ctx.on("page", (p) => {
    p.on("pageerror", (e) => problems.push("pageerror: " + e.message));
    p.on("console", (m) => { const t = m.text();
      if (m.type() === "error" && !/fonts\.(googleapis|gstatic)|ERR_(NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|CONNECTION)|Failed to load resource/.test(t)) problems.push("console: " + t);
      if (/Content Security Policy|Refused to/i.test(t)) problems.push("CSP: " + t); });
  });
  return ctx;
}
const toast = (page, text) => page.locator("#toasts .toast", { hasText: text }).first().waitFor({ timeout: 8000 });
const imgLoaded = (loc) => loc.evaluate((el) => el.complete && el.naturalWidth > 0);

/* ---------------- fixtures ---------------- */
const owner = await register("RESTAURANT_OWNER", "asha"), owner2 = await register("RESTAURANT_OWNER", "pizzaowner");
const customer = await register("CUSTOMER", "rohan"), partner = await register("DELIVERY_PARTNER", "dev");
const mk = async (o, name, items) => {
  const r = (await api("POST", "/restaurants", { token: o.token, body: { name, cuisine_type: "North Indian", address: "Block C, Campus Road", phone: "+91 11 2345 6789", opening_time: "08:00", closing_time: "23:00" } })).body;
  const ids = {};
  for (const [n, price, veg] of items) ids[n] = (await api("POST", "/menu", { token: o.token, body: { restaurant_id: r.id, name: n, price: String(price), is_vegetarian: veg } })).body.id;
  return { id: r.id, name, items: ids };
};
const hub = await mk(owner, `Food Hub ${run}`, [["Paneer Tikka", 150, true], ["Naan", 40, true], ["Mango Shake", 80, true], ["Dal Makhani", 120, true]]);
const pizza = await mk(owner2, `Pizza Co ${run}`, [["Margherita Pizza", 300, true], ["Garlic Bread", 90, true]]);
const addr = (await api("POST", "/addresses", { token: customer.token, body: { label: "Hostel", recipient_name: "Rohan Gupta", phone: "+91 98765 43210", address_line: "Block C, Room 214, Campus Road", landmark: "Near the library" } })).body;
async function order(shop, lines, { pay = true, deliver = false } = {}) {
  await api("DELETE", "/cart", { token: customer.token });
  for (const [n, q] of lines) await api("POST", "/cart/items", { token: customer.token, body: { menu_item_id: shop.items[n], quantity: q } });
  const o = (await api("POST", "/orders", { token: customer.token, body: { address_id: addr.id } })).body;
  if (pay) await api("POST", `/payments/orders/${o.id}/pay`, { token: customer.token, body: { method: "UPI", outcome: "SUCCESS" } });
  if (deliver) {
    const own = shop === hub ? owner : owner2;
    for (const s of ["ACCEPTED", "PREPARING", "READY_FOR_PICKUP"]) await api("PATCH", `/orders/${o.id}/status`, { token: own.token, body: { status: s } });
    await api("POST", `/orders/${o.id}/assign`, { token: own.token, body: { delivery_partner_id: partner.user.id } });
    await api("POST", `/deliveries/${o.id}/accept`, { token: partner.token });
    for (const s of ["OUT_FOR_DELIVERY", "DELIVERED"]) await api("PATCH", `/deliveries/${o.id}/status`, { token: partner.token, body: { status: s } });
  }
  return o;
}
const d1 = await order(hub, [["Paneer Tikka", 2]], { deliver: true });
await order(hub, [["Paneer Tikka", 1], ["Naan", 2]], { deliver: true });
await order(pizza, [["Margherita Pizza", 1]], { deliver: true });
const unpaid = await order(hub, [["Mango Shake", 1]], { pay: false });

/* ---------------------------------------------------------------- */
await step("Production mode: docs hidden, CORS locked to the frontend, security headers, health", async () => {
  check((await fetch(API + "/docs")).status === 404 && (await fetch(API + "/openapi.json")).status === 404 && (await fetch(API + "/redoc")).status === 404, "/docs, /redoc and /openapi.json are disabled in production");
  const ok = await fetch(API + "/restaurants", { method: "OPTIONS", headers: { Origin: FE, "Access-Control-Request-Method": "GET" } });
  const bad = await fetch(API + "/restaurants", { method: "OPTIONS", headers: { Origin: "http://localhost:5500", "Access-Control-Request-Method": "GET" } });
  const evil = await fetch(API + "/restaurants", { method: "OPTIONS", headers: { Origin: "https://evil.example", "Access-Control-Request-Method": "GET" } });
  check(ok.headers.get("access-control-allow-origin") === FE, "CORS allows FRONTEND_URL");
  check(!bad.headers.get("access-control-allow-origin") && !evil.headers.get("access-control-allow-origin"), "CORS rejects the dev origin and unknown origins in production");
  const h = await fetch(API + "/health"); const j = await h.json();
  check(h.status === 200 && j.environment === "production" && j.services.storage === "supabase" && j.services.gemini_configured === true && j.services.reminders_running === true, "/health reports production, supabase storage, gemini configured, reminders running");
  check((h.headers.get("strict-transport-security") || "").includes("max-age") && h.headers.get("x-content-type-options") === "nosniff" && !!h.headers.get("x-request-id"), "HSTS, nosniff and a request id are sent");
  check(!JSON.stringify(j).includes(SECRETS[0]) && !JSON.stringify(j).includes("rehearsal"), "/health exposes no keys");
});

/* ---------------------------------------------------------------- */
const cctx = await ctxFor(customer); const cpage = await cctx.newPage();
await step("My Order Insights: statistics + Gemini summary + recommendations", async () => {
  await cpage.goto(FE + "/insights.html");
  await cpage.locator(".ai-card .ai-tag").waitFor();
  check((await cpage.textContent(".fact")).includes("You ordered Paneer Tikka 3 times this month"), "first highlight: 'You ordered Paneer Tikka 3 times this month.'");
  const facts = await cpage.locator(".fact").allTextContents();
  check(facts.some((f) => f.includes(`Your most frequently visited restaurant is Food Hub ${run} (2 orders)`)), "highlight names the most visited restaurant");
  check((await cpage.textContent(".stats")).includes("₹931.50") && (await cpage.textContent(".stats")).includes("₹310.50"), "total spent ₹931.50 and average ₹310.50 are exact");
  check((await cpage.textContent(".ai-card")).includes("3 orders so far"), "AI summary (from Gemini) is displayed");
  check(await cpage.locator(".ai-card .disclaimer").count() === 1, "AI text is labelled as AI-generated");
  check((await cpage.textContent(".insight-cols")).includes("Paneer Tikka") && (await cpage.textContent(".insight-cols")).includes("3×"), "top dishes list shows Paneer Tikka 3×");
  check(await cpage.locator(".month-row").count() === 6, "six-month spending chart");
  await cpage.locator(".reco").first().waitFor();
  const recs = await cpage.locator(".reco h3").allTextContents();
  check(recs.length >= 1 && !recs.some((r) => /Paneer Tikka|Naan|Margherita/.test(r)), `recommendations are new items (${recs.map((r) => r.trim()).join(", ")})`);
  await cpage.locator(".reco [data-add]").first().click(); await toast(cpage, "Added");
  await cpage.waitForFunction(() => Number(document.querySelector("#cart-count")?.textContent) >= 1);
  check(true, "a recommended dish can be added to the cart in one click");
  await cpage.screenshot({ path: `${SHOTS}/p3-01-insights.png`, fullPage: true });
});

await step("Insights degrade gracefully when Gemini fails, is rate limited or returns garbage", async () => {
  for (const [mode, expect] of [["500", "unavailable"], ["429", "busy"], ["garbage", "couldn't use"]]) {
    await sleep(3300); // let the short rehearsal back-off (3 s) expire
    setFake("gemini_mode", mode);
    await cpage.click("#refresh");
    await cpage.locator(".ai-card .banner--info").waitFor();
    const t = (await cpage.textContent(".ai-card .banner--info")).toLowerCase();
    check(t.includes(expect.toLowerCase()), `Gemini '${mode}' → friendly notice ("${t.slice(0, 55)}…")`);
    check(await cpage.locator(".fact").count() >= 3 && (await cpage.textContent(".stats")).includes("₹931.50"), `statistics still shown with Gemini '${mode}'`);
    check(await cpage.locator(".ai-card .ai-tag").count() === 0, "rules-based text is not labelled as AI");
    check(!(await cpage.textContent("body")).match(/rehearsal|Traceback|AIza|HTTP 5/), "no internal details shown to the customer");
  }
  setFake("gemini_mode", "ok"); await sleep(3300);
  await cpage.click("#refresh"); await cpage.locator(".ai-card .ai-tag").waitFor();
  check(true, "AI summary returns once Gemini recovers");
  const ocx = await ctxFor(owner); const op = await ocx.newPage();
  await op.goto(FE + "/insights.html"); await op.waitForURL("**/owner-dashboard.html"); check(true, "restaurant owners are bounced from the customer-only insights page"); await ocx.close();
  const anon = await ctxFor(null); const ap = await anon.newPage(); await ap.goto(FE + "/insights.html"); await ap.waitForURL(/login\.html\?next=insights\.html/); check(true, "anonymous visitors are sent to login"); await anon.close();
});

/* ---------------------------------------------------------------- */
await step("Images: customer profile photo through Supabase Storage", async () => {
  await cpage.goto(FE + "/profile.html"); await cpage.waitForFunction(() => document.querySelector("#full_name").value.length > 0);
  await cpage.setInputFiles("#avatar-file", IMG);
  await cpage.locator("#avatar-slot img.avatar--lg").waitFor();
  const src = await cpage.getAttribute("#avatar-slot img", "src");
  check(src.startsWith(`${FAKE_SB}/storage/v1/object/public/campusbite-images/avatars/`), "photo is served from the Supabase bucket URL");
  check(await imgLoaded(cpage.locator("#avatar-slot img")) && await imgLoaded(cpage.locator("#site-header img.avatar")), "image loads in the profile and in the header (CSP allows the storage origin)");
  check((await api("GET", "/users/me", { token: customer.token })).body.profile_picture_url === src, "the URL is stored in PostgreSQL");
  const direct = await fetch(src); check(direct.status === 200 && direct.headers.get("content-type") === "image/png", "the stored object is publicly readable");
  await cpage.reload(); await cpage.locator("#avatar-slot img.avatar--lg").waitFor();
  check(await cpage.getAttribute("#avatar-slot img", "src") === src, "photo persists after reload");
  // storage outage: clear error, nothing changes
  setFake("supabase_fail", 1);
  await cpage.setInputFiles("#avatar-file", IMG); await toast(cpage, "temporarily unavailable");
  check(await cpage.getAttribute("#avatar-slot img", "src") === src, "during a storage outage the user sees an error and keeps the old photo");
  // client-side validation (no network call)
  await cpage.setInputFiles("#avatar-file", { name: "x.gif", mimeType: "image/gif", buffer: Buffer.from("GIF89a") }); await toast(cpage, "JPEG, PNG or WebP");
  check(true, "unsupported file types are rejected in the browser before upload");
  await cpage.click("#avatar-remove"); await cpage.click(".modal [data-act=yes]"); await toast(cpage, "Photo removed");
  check((await fetch(src)).status === 404 && (await api("GET", "/users/me", { token: customer.token })).body.profile_picture_url === null, "removing the photo deletes the stored object and clears the URL");
});

const octx = await ctxFor(owner); const opage = await octx.newPage();
await step("Images: restaurant owner profile photo, cover photo and food photos", async () => {
  await opage.goto(FE + "/profile.html"); await opage.waitForFunction(() => document.querySelector("#full_name").value.length > 0);
  await opage.setInputFiles("#avatar-file", IMG); await opage.locator("#avatar-slot img.avatar--lg").waitFor();
  check((await opage.getAttribute("#avatar-slot img", "src")).includes("/avatars/") && await imgLoaded(opage.locator("#avatar-slot img")), "restaurant owner can upload a profile photo");
  await opage.goto(`${FE}/owner-restaurant.html?id=${hub.id}`); await opage.locator("#image-card:not(.hidden)").waitFor();
  await opage.setInputFiles("#rest-image", IMG); await opage.locator("#rest-preview img").waitFor();
  check((await opage.getAttribute("#rest-preview img", "src")).includes("/restaurants/"), "cover photo stored under restaurants/");
  await opage.goto(`${FE}/owner-menu.html?restaurant_id=${hub.id}`); await opage.locator(".item-row").first().waitFor();
  await opage.click("#add-item"); await opage.fill("#f-name", "Photo Paratha"); await opage.fill("#f-price", "60"); await opage.setInputFiles("#f-img", IMG);
  await opage.click(".modal button[type=submit]");
  const row = opage.locator(".item-row", { hasText: "Photo Paratha" }); await row.locator("img").waitFor();
  const foodSrc = await row.locator("img").getAttribute("src");
  check(foodSrc.includes("/food/") && await imgLoaded(row.locator("img")), "food photo uploaded and rendered");
  const publicPage = await cctx.newPage(); await publicPage.goto(`${FE}/restaurant.html?id=${hub.id}`);
  await publicPage.locator(".rest-hero .media img").waitFor(); await publicPage.locator(".dish", { hasText: "Photo Paratha" }).locator("img").waitFor();
  check(await imgLoaded(publicPage.locator(".rest-hero .media img")) && await imgLoaded(publicPage.locator(".dish", { hasText: "Photo Paratha" }).locator("img")), "customers see the cover and food photos on the public restaurant page");
  await publicPage.close();
  await row.locator("[data-act=delete]").click(); await opage.click(".modal [data-act=yes]"); await toast(opage, "Item deleted");
  await sleep(300); check((await fetch(foodSrc)).status === 404, "deleting a dish deletes its photo from storage");
  // permissions: another owner can't upload to this dish
  const item = hub.items["Naan"];
  const form = new FormData(); form.append("file", new Blob([fs.readFileSync(IMG)], { type: "image/png" }), "x.png");
  const other = await fetch(`${API}/menu/${item}/image`, { method: "POST", headers: { Authorization: "Bearer " + owner2.token }, body: form });
  const cust = await fetch(`${API}/menu/${item}/image`, { method: "POST", headers: { Authorization: "Bearer " + customer.token }, body: form });
  check(other.status === 403 && cust.status === 403, "another owner and a customer are refused with 403 (nothing stored)");
});

const pctx = await ctxFor(partner); const ppage = await pctx.newPage();
await step("Images: delivery partner profile photo", async () => {
  await ppage.goto(FE + "/profile.html"); await ppage.waitForFunction(() => document.querySelector("#full_name").value.length > 0);
  await ppage.setInputFiles("#avatar-file", IMG); await ppage.locator("#avatar-slot img.avatar--lg").waitFor();
  check(await imgLoaded(ppage.locator("#site-header img.avatar")), "delivery partners can upload a profile photo too");
});

/* ---------------------------------------------------------------- */
await step("Background reminders: a real scheduler tick notifies the restaurant owner exactly once", async () => {
  const o = await order(hub, [["Dal Makhani", 1]]);               // paid, PENDING, nobody reacts
  const fresh = await order(hub, [["Naan", 1]]);                  // paid just now: must NOT be reminded
  const notes = async () => (await api("GET", "/notifications?page_size=100", { token: owner.token })).body.items.filter((n) => n.type === "ORDER_REMINDER");
  await sleep(4500);
  check((await notes()).every((n) => n.order_id !== o.id), "no reminder while the order is still fresh");
  sql(`UPDATE orders SET paid_at = now() - interval '30 minutes' WHERE id = ${o.id}`);
  let mine = [];
  for (let i = 0; i < 30 && !mine.length; i++) { await sleep(500); mine = (await notes()).filter((n) => n.order_id === o.id); }
  check(mine.length === 1, "the scheduler created a reminder within a few seconds");
  const msg = mine[0]?.message || "";
  check(msg.includes(o.order_number) && msg.includes(`ID ${o.id}`) && msg.includes(`Food Hub ${run}`) && /30 minutes/.test(msg) && /Action required: accept or reject/i.test(msg), "reminder contains order id/number, restaurant, time since update and the required action");
  await sleep(7000); // ~3 more scheduler ticks
  check((await notes()).filter((n) => n.order_id === o.id).length === 1, "no repeat reminders for the same unchanged order");
  check((await notes()).every((n) => n.order_id !== fresh.id), "orders that are not stale are never reminded");
  await opage.goto(FE + "/notifications.html"); await opage.locator(".notif--reminder").first().waitFor();
  check((await opage.textContent(".notif--reminder")).includes("Action required"), "the reminder appears in the owner's notifications");
  check((await opage.locator("#bell-count").textContent()) !== "", "the bell shows an unread count");
  await opage.screenshot({ path: `${SHOTS}/p3-02-reminder.png` });
  await opage.click(".notif--reminder a[data-open]"); await opage.waitForURL(/owner-order\.html\?id=\d+/);
  await opage.click('[data-op="accept"]'); await toast(opage, "Order accepted");
  check(true, "owner follows the reminder, opens the order and accepts it");
});

/* ---------------------------------------------------------------- */
await step("Dashboards: all three roles", async () => {
  await opage.goto(FE + "/owner-dashboard.html"); await opage.locator("#owner-stats .stat").first().waitFor(); await opage.locator(".manage-card").first().waitFor();
  check(await opage.locator("#owner-stats .stat").count() === 6, "owner dashboard shows six stat cards");
  await opage.screenshot({ path: `${SHOTS}/p3-03-owner-dashboard.png`, fullPage: true });
  await cpage.goto(FE + "/dashboard.html"); await cpage.locator("#stats .stat").first().waitFor(); await cpage.locator(".teaser").waitFor();
  check((await cpage.textContent("#stats")).includes("Total spent") && (await cpage.textContent("#stats")).includes("Orders placed") && await cpage.locator(".teaser").isVisible(), "customer dashboard shows stats and the Insights shortcut");
  await cpage.screenshot({ path: `${SHOTS}/p3-04-customer-dashboard.png`, fullPage: true });
  await ppage.goto(FE + "/delivery-dashboard.html"); await ppage.locator("#stats .stat").first().waitFor();
  check((await ppage.textContent("#stats")).includes("Delivered in total"), "delivery dashboard shows its stats");
});

/* ---------------------------------------------------------------- */
const pagesFor = {
  public: ["index.html", "login.html", "register.html", "restaurants.html", "restaurants.html?tab=dishes", `restaurant.html?id=${hub.id}`],
  customer: ["dashboard.html", "profile.html", "cart.html", "checkout.html", `payment.html?order=${unpaid.id}`, "orders.html", `order.html?id=${d1.id}`, "reviews.html", "refunds.html", "addresses.html", "notifications.html", "insights.html"],
  owner: ["owner-dashboard.html", `owner-restaurant.html?id=${hub.id}`, `owner-menu.html?restaurant_id=${hub.id}`, "owner-orders.html", `owner-order.html?id=${d1.id}`, "owner-reviews.html", "owner-refunds.html", "profile.html", "notifications.html"],
  partner: ["delivery-dashboard.html", "delivery-assigned.html", "delivery-active.html", "delivery-history.html", `delivery-order.html?id=${d1.id}`, "profile.html", "notifications.html"],
};
const accounts = { public: null, customer, owner, partner };
await api("DELETE", "/cart", { token: customer.token }); await api("POST", "/cart/items", { token: customer.token, body: { menu_item_id: pizza.items["Garlic Bread"], quantity: 2 } });
for (const [label, vp] of [["desktop", { width: 1280, height: 900 }], ["mobile 390px", { width: 390, height: 844 }]]) {
  await step(`Responsive sweep (${label}): every page, every role`, async () => {
    for (const [role, pages] of Object.entries(pagesFor)) {
      const ctx = await ctxFor(accounts[role], vp); const page = await ctx.newPage(); let bad = [];
      for (const path of pages) {
        const before = problems.length;
        await page.goto(`${FE}/${path}`); await page.waitForLoadState("load"); await sleep(700);
        const info = await page.evaluate(() => ({ over: document.documentElement.scrollWidth > window.innerWidth + 1 ? ([...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && getComputedStyle(e).position !== 'fixed').map((e) => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : ''))[0] || 'unknown') : false, h1: !!document.querySelector("h1, .hero h1, .rest-hero h1"), text: document.body.innerText, url: location.pathname.split("/").pop() }));
        const problem = [info.over && "horizontal overflow at " + info.over, !info.h1 && "no heading", /\bundefined\b|\bNaN\b|\[object Object\]/.test(info.text) && "undefined/NaN/[object Object] on screen", problems.length > before && "console error: " + problems.slice(before).join("; ").slice(0, 120), !path.startsWith(info.url.split("?")[0]) && path.split("?")[0] !== info.url && `redirected to ${info.url}`].filter(Boolean);
        if (problem.length) bad.push(`${path}: ${problem.join(", ")}`);
        if (vp.width === 390 && ["insights.html", "owner-orders.html", "delivery-dashboard.html", `order.html?id=${d1.id}`].includes(path)) await page.screenshot({ path: `${SHOTS}/p3-m-${path.split(/[.?]/)[0]}.png`, fullPage: true });
      }
      check(bad.length === 0, `${role}: ${pages.length} pages OK` + (bad.length ? " → " + bad.join(" | ") : ""));
      await ctx.close();
    }
  });
}

await step("No secrets reach the browser", async () => {
  const files = []; const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => (e.isDirectory() ? walk(`${d}/${e.name}`) : /\.(html|js|css|svg)$/.test(e.name) && files.push(`${d}/${e.name}`)));
  walk(DIST);
  const blob = files.map((f) => fs.readFileSync(f, "utf8")).join("\n");
  check(files.length > 60, `${files.length} deployed frontend files scanned`);
  check(SECRETS.every((s) => !blob.includes(s)) && !/GEMINI_API_KEY|SUPABASE_KEY|JWT_SECRET|service_role|AIza[0-9A-Za-z_-]{20}|sb_secret_/.test(blob), "no API key, Supabase key or JWT secret appears in any frontend file");
  check(fs.readFileSync(`${DIST}/js/env.js`, "utf8").includes(API) && /connect-src 'self' http:\/\/localhost:8000;/.test(fs.readFileSync(`${DIST}/index.html`, "utf8")), "the build injected the API URL and rewrote the CSP");
  const html = await (await fetch(`${FE}/insights.html`)).text();
  check(!SECRETS.some((s) => html.includes(s)), "served pages contain none of the secrets");
});

await step("Log audit: structured, request-correlated, and free of secrets", async () => {
  const lines = fs.readFileSync(API_LOG, "utf8").split("\n").filter(Boolean);
  let parsed = 0, withId = 0, requests = 0; const badSecret = [];
  for (const l of lines) {
    try { const j = JSON.parse(l); parsed++; if (j.request_id && j.request_id !== "-") withId++; if (/ -> \d{3} in \d+ ms/.test(j.message)) requests++; } catch {}
    for (const s of [...SECRETS, PW, ...tokens]) if (l.includes(s)) badSecret.push(s.slice(0, 12) + "…");
  }
  check(lines.length > 200 && parsed === lines.length, `${lines.length} log lines, all valid JSON`);
  check(requests > 100 && withId > 100, `${requests} request lines carry method, path, status, duration and a request id`);
  check(badSecret.length === 0, "no password, JWT, Supabase key, Gemini key or JWT secret in the log file" + (badSecret.length ? ": " + badSecret.slice(0, 3) : ""));
  check(lines.some((l) => /Reminder sent: order/.test(l)) && lines.some((l) => /Scheduler started/.test(l)), "scheduler start and reminder events are logged");
  check(!lines.some((l) => /generateContent\?key=|x-goog-api-key|Authorization/i.test(l)), "no upstream auth headers or key-bearing URLs are logged");
  check(!lines.some((l) => /"level": ?"(ERROR|CRITICAL)"/.test(l) && /Traceback/.test(l) && !/storage|Supabase/i.test(l)), "no unexpected stack traces in the log");
});

check(problems.length === 0, "no JS errors or CSP violations on any page" + (problems.length ? ": " + [...new Set(problems)].slice(0, 5).join(" | ") : ""));
await browser.close();
console.log(`\n==== ${passed} checks passed, ${failures.length} failed ====`);
failures.forEach((f) => console.log(" -", f));
process.exit(failures.length ? 1 : 0);
