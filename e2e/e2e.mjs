/* Browser integration tests: real Chromium -> static frontend -> FastAPI -> PostgreSQL.
   Prereqs: backend on :8000, frontend served on :5500 (see README). Run: node e2e.mjs */
import { chromium } from "playwright-core";
import chromiumBin from "@sparticuz/chromium";
import fs from "node:fs";

const FE = process.env.FE_URL || "http://localhost:5500";
const API = process.env.API_URL || "http://localhost:8000";
const SHOTS = process.env.SHOTS_DIR || "./screenshots";
const IMG_FOOD = process.env.IMG_FOOD || "/tmp/e2e_food.png";
const IMG_COVER = process.env.IMG_COVER || "/tmp/e2e_cover.jpg";
fs.mkdirSync(SHOTS, { recursive: true });

let passed = 0; const failures = [];
const check = (cond, msg) => { if (cond) { passed++; console.log("  ✓", msg); } else { failures.push(msg); console.log("  ✗ FAIL:", msg); } };
async function step(name, fn) {
  console.log("\n▶", name);
  try { await fn(); } catch (e) { failures.push(name + " → " + e.message.split("\n")[0]); console.log("  ✗ ERROR:", e.message.split("\n")[0]); }
}

const run = Date.now().toString(36);
const PW = "Passw0rd!x";
const api = async (method, path, { token, body } = {}) => {
  const r = await fetch(API + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) }, body: body ? JSON.stringify(body) : undefined });
  let j = null; try { j = await r.json(); } catch {}
  return { status: r.status, body: j, headers: r.headers };
};

const browser = await chromium.launch({ executablePath: await chromiumBin.executablePath(), args: chromiumBin.args.filter((a) => !["--single-process", "--no-zygote"].includes(a)), headless: true });
const consoleProblems = [];
async function newCtx(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, ...opts });
  ctx.on("page", (p) => {
    p.on("pageerror", (e) => consoleProblems.push("pageerror: " + e.message));
    p.on("console", (m) => {
      const t = m.text();
      if (m.type() === "error" && !/fonts\.(googleapis|gstatic)|ERR_(NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|CONNECTION)|status of (401|404|409|403|422|413|415|429)|Failed to load resource/.test(t)) consoleProblems.push(m.type() + ": " + t);
      if (/Content Security Policy|Refused to/i.test(t)) consoleProblems.push("CSP: " + t);
    });
  });
  return ctx;
}
const sessionOf = (page) => page.evaluate(() => JSON.parse(localStorage.getItem("campusbite.session") || "null"));
const toast = (page, text) => page.locator("#toasts .toast", { hasText: text }).first().waitFor({ timeout: 5000 });

/* ============ shared state ============ */
const owner = { name: "Asha Verma", email: `asha.${run}@campus.edu` };
const customer = { name: "Rohan Gupta", email: `rohan.${run}@campus.edu` };
let restId, ownerToken, restName = `Spice Garden ${run}`;

/* ---------------------------------------------------------------- */
await step("Home page renders on an empty database", async () => {
  const ctx = await newCtx(); const page = await ctx.newPage();
  await page.goto(FE + "/index.html");
  await page.locator("#hero-title").waitFor();
  const h1 = await page.textContent("#hero-title");
  check(/lunch|breakfast|snack|dinner|midnight/i.test(h1), `time-of-day headline shown ("${h1}")`);
  await page.locator("#open-grid").waitFor();
  await page.waitForFunction(() => !document.querySelector("#open-grid .skeleton"));
  check(await page.locator("#open-grid .empty, #open-grid .r-card").count() > 0, "open-now section resolved (cards or empty state)");
  check(await page.locator("#site-header .nav-links a", { hasText: "Log in" }).count() === 1, "public nav shows Log in");
  const signup = page.locator("#site-header a.btn--primary", { hasText: "Sign up" });
  const bg = await signup.evaluate((el) => getComputedStyle(el).backgroundColor);
  check(await signup.isVisible() && bg !== "rgba(0, 0, 0, 0)", `'Sign up' button is visibly styled (bg ${bg})`);
  await page.screenshot({ path: `${SHOTS}/01-home-empty.png` });
  await ctx.close();
});

/* ---------------------------------------------------------------- */
await step("Owner registers through the UI (role pre-selected from link)", async () => {
  const ctx = await newCtx(); const page = await ctx.newPage();
  await page.goto(FE + "/register.html?role=RESTAURANT_OWNER");
  check(await page.isChecked("input[name=role][value=RESTAURANT_OWNER]"), "owner role pre-selected from ?role=");
  // client-side validation: weak password never reaches the server
  await page.fill("#full_name", owner.name); await page.fill("#email", owner.email); await page.fill("#password", "abcdefgh");
  await page.click("button[type=submit]");
  check(/letter and one number/.test(await page.textContent("#register-form .form-error")), "weak password rejected client-side with message");
  await page.fill("#phone", "+91 98765 43210"); await page.fill("#password", PW);
  await page.click("button[type=submit]");
  await page.waitForURL("**/owner-dashboard.html");
  await toast(page, "Add your first restaurant");
  const s = await sessionOf(page);
  check(s && s.user.role === "RESTAURANT_OWNER" && s.token.split(".").length === 3, "JWT stored in session with owner role");
  ownerToken = s.token;
  check(await page.locator(".empty", { hasText: "haven't listed a restaurant" }).count() === 1, "owner dashboard shows empty state");
  check(await page.locator("#site-header .nav-links a", { hasText: "My restaurants" }).count() === 1, "owner nav shows My restaurants");
  await page.screenshot({ path: `${SHOTS}/02-owner-empty.png` });

  // duplicate registration shows server error inline
  const ctx2 = await newCtx(); const p2 = await ctx2.newPage();
  await p2.goto(FE + "/register.html");
  await p2.fill("#full_name", "Someone Else"); await p2.fill("#email", owner.email); await p2.fill("#password", PW);
  await p2.click("button[type=submit]");
  await p2.locator("#register-form .form-error", { hasText: "already exists" }).waitFor();
  check(true, "duplicate email shows 'already exists' inline");
  await ctx2.close();

  // keep the owner's context for the rest of the owner flow
  globalThis.ownerCtx = ctx; globalThis.ownerPage = page;
});

/* ---------------------------------------------------------------- */
await step("Owner creates a restaurant profile and uploads a cover photo", async () => {
  const page = globalThis.ownerPage;
  await page.click("text=Add your first restaurant");
  await page.waitForURL("**/owner-restaurant.html");
  await page.fill("#name", restName);
  await page.fill("#cuisine_type", "North Indian");
  await page.fill("#description", "Thalis, tikka and chaat, made fresh between lectures.");
  await page.fill("#address", "Hostel Block C, Campus Road");
  await page.fill("#phone", "+91 11 2345 6789");
  await page.fill("#opening_time", "09:00"); await page.fill("#closing_time", "22:30");
  await page.click("#save-btn");
  await page.waitForURL(/owner-restaurant\.html\?id=\d+/);
  restId = Number(new URL(page.url()).searchParams.get("id"));
  await toast(page, "is live");
  check(restId > 0, `restaurant created (id ${restId}) and page switched to edit mode`);
  check(await page.inputValue("#opening_time") === "09:00", "times round-trip from the API");
  await page.setInputFiles("#rest-image", IMG_COVER);
  await page.locator("#rest-preview img").waitFor();
  check(/\/uploads\/restaurants\/.+\.jpg$/.test(await page.getAttribute("#rest-preview img", "src")), "cover photo uploaded and served from /uploads");
  await page.fill("#phone", "not a phone"); await page.click("#save-btn");
  await page.locator("#rest-form .field--invalid .field-error").first().waitFor();
  check(true, "server validation error rendered next to the phone field");
  await page.fill("#phone", "+91 11 2345 6789"); await page.click("#save-btn"); await toast(page, "Restaurant saved");
  check(true, "edit saved with toast");
});

/* ---------------------------------------------------------------- */
await step("Owner builds the menu: categories, items, images, availability, edit, delete", async () => {
  const page = globalThis.ownerPage;
  await page.click("#menu-link");
  await page.waitForURL(/owner-menu\.html\?restaurant_id=\d+/);
  for (const c of ["Mains", "Starters"]) {
    await page.fill("#cat-name", c); await page.press("#cat-name", "Enter");
    await page.locator("#cat-list li", { hasText: c }).waitFor();
  }
  check(await page.locator("#cat-list li").count() === 2, "two categories added");
  await page.fill("#cat-name", "Mains"); await page.press("#cat-name", "Enter");
  await page.locator("#cat-error", { hasText: "already" }).waitFor();
  check(true, "duplicate category rejected with message");

  const addItem = async (name, price, cat, veg = true, file = null, desc = "") => {
    await page.click("#add-item");
    await page.fill("#f-name", name); await page.fill("#f-price", String(price));
    if (cat) await page.selectOption("#f-cat", { label: cat });
    if (desc) await page.fill("#f-desc", desc);
    if (!veg) await page.uncheck("input[name=is_vegetarian]"); else await page.check("input[name=is_vegetarian]");
    if (file) await page.setInputFiles("#f-img", file);
    await page.click(".modal button[type=submit]");
  };
  await addItem("Paneer Butter Masala", 220, "Mains", true, IMG_FOOD, "Creamy tomato gravy with soft paneer cubes.");
  await page.locator(".item-row", { hasText: "Paneer Butter Masala" }).waitFor();
  await toast(page, "Item added");
  await page.locator(".item-row", { hasText: "Paneer Butter Masala" }).locator("img").waitFor();
  check(true, "item created with uploaded photo");
  await addItem("Chicken Tikka", 280, "Starters", false);
  await page.locator(".item-row", { hasText: "Chicken Tikka" }).waitFor();
  await addItem("Samosa", 40, "Starters", true);
  await page.locator(".item-row", { hasText: "Samosa" }).waitFor();

  await addItem("Samosa", 45, "Starters");
  await page.locator(".modal .form-error", { hasText: "already has" }).waitFor();
  check(true, "duplicate item name rejected inside the modal");
  await page.fill("#f-name", "Samosa Chaat"); await page.fill("#f-price", "-5"); await page.click(".modal button[type=submit]");
  check(await page.locator(".modal").count() === 1, "negative price blocked, modal stays open");
  await page.click(".modal [data-close]");

  const row = (n) => page.locator(".item-row", { hasText: n });
  await row("Chicken Tikka").locator(".switch").click();
  await row("Chicken Tikka").locator("[data-avail-label]", { hasText: "Sold out" }).waitFor();
  check(true, "availability toggled to Sold out (persisted via API)");

  await row("Paneer Butter Masala").locator("[data-act=edit]").click();
  await page.fill("#f-price", "250"); await page.click(".modal button[type=submit]");
  await row("Paneer Butter Masala").locator("text=₹250").waitFor();
  check(true, "price updated to ₹250");

  await addItem("Temp Dish", 10, null);
  await row("Temp Dish").waitFor();
  await row("Temp Dish").locator("[data-act=delete]").click();
  await page.click(".modal [data-act=yes]");
  await page.waitForFunction(() => !document.body.innerText.includes("Temp Dish"));
  check(true, "item deleted after confirmation dialog");

  await page.fill("#i-q", "samosa"); await page.waitForFunction(() => document.querySelectorAll(".item-row").length === 1);
  check(true, "owner item search filters the list");
  await page.fill("#i-q", ""); await page.selectOption("#i-cat", { label: "Starters" });
  await page.waitForFunction(() => document.querySelectorAll(".item-row").length === 2);
  check(true, "owner category filter works");
  await page.screenshot({ path: `${SHOTS}/03-owner-menu.png`, fullPage: true });
});

/* ---------------------------------------------------------------- */
await step("Seed extra data via the API (pagination, second restaurant, XSS probe)", async () => {
  const s = await sessionOf(globalThis.ownerPage);
  for (let i = 1; i <= 14; i++) {
    const r = await api("POST", "/menu", { token: s.token, body: { restaurant_id: restId, name: `Bulk Dish ${String(i).padStart(2, "0")}`, price: String(50 + i * 10), is_vegetarian: i % 2 === 0 } });
    if (r.status !== 201) throw new Error("seed item failed " + JSON.stringify(r.body));
  }
  const b = await api("POST", "/restaurants", { token: s.token, body: { name: `Brew & Bites ${run}`, cuisine_type: "Beverages", address: "Library Lawn", is_open: false } });
  check(b.status === 201, "second (closed) restaurant created");
  const x = await api("POST", "/restaurants", { token: s.token, body: { name: `<img src=x onerror=window.__xss=1> ${run}`, cuisine_type: "Fast food", address: "<script>window.__xss=2</script> Gate 2" } });
  check(x.status === 201, "restaurant with HTML in its name/address accepted as plain text");
});

/* ---------------------------------------------------------------- */
await step("Route guards & roles in the browser", async () => {
  // anonymous
  let ctx = await newCtx(); let page = await ctx.newPage();
  await page.goto(FE + "/owner-dashboard.html");
  await page.waitForURL(/login\.html\?next=owner-dashboard\.html/);
  check(true, "anonymous user redirected to login with ?next=");
  await ctx.close();

  // customer registers (UI) and is bounced from owner pages
  ctx = await newCtx(); page = await ctx.newPage();
  await page.goto(FE + "/register.html");
  await page.fill("#full_name", customer.name); await page.fill("#email", customer.email); await page.fill("#password", PW);
  await page.click("button[type=submit]");
  await page.waitForURL("**/dashboard.html");
  check((await page.textContent("#greeting")) === "Hi, Rohan", "customer dashboard greets by first name");
  await page.waitForFunction(() => !document.querySelector("#open-grid .skeleton"));
  check(await page.locator("#open-grid .r-card").count() >= 1, "dashboard lists open restaurants from the API");
  await page.goto(FE + "/owner-dashboard.html");
  await page.waitForURL("**/dashboard.html");
  await toast(page, "isn't available for your account");
  check(true, "customer bounced from owner dashboard with a toast");
  await page.goto(FE + "/owner-menu.html?restaurant_id=" + restId);
  await page.waitForURL("**/dashboard.html");
  check(true, "customer bounced from owner menu page");
  // raw API check with the customer's token
  const cs = await sessionOf(page);
  const forbidden = await api("POST", "/restaurants", { token: cs.token, body: { name: "Nope Nope", cuisine_type: "X Y", address: "Somewhere" } });
  check(forbidden.status === 403, "API also forbids customer creating a restaurant (403)");
  globalThis.custCtx = ctx; globalThis.custPage = page; globalThis.custToken = cs.token;
});

await step("Another owner cannot touch this owner's restaurant (UI + API)", async () => {
  const o2 = await api("POST", "/auth/register", { body: { email: `other.${run}@campus.edu`, password: PW, full_name: "Other Owner", role: "RESTAURANT_OWNER" } });
  check(o2.status === 201, "second owner registered");
  const ctx = await newCtx(); await ctx.addInitScript((s) => { try { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("campusbite.session", JSON.stringify(s)); sessionStorage.setItem("seeded", "1"); } } catch (e) {} },
    { token: o2.body.access_token, user: o2.body.user, expires_at: Date.now() + 3600e3 });
  const page = await ctx.newPage();
  await page.goto(`${FE}/owner-restaurant.html?id=${restId}`);
  await page.waitForURL("**/owner-dashboard.html");
  await toast(page, "only manage your own");
  check(true, "edit page bounces other owner with message");
  await page.goto(`${FE}/owner-menu.html?restaurant_id=${restId}`);
  await page.waitForURL("**/owner-dashboard.html");
  check(true, "menu page bounces other owner");
  const t = o2.body.access_token;
  const items = (await api("GET", `/menu?restaurant_id=${restId}&page_size=1`)).body.items;
  const r1 = await api("PATCH", `/restaurants/${restId}`, { token: t, body: { name: "Hijacked" } });
  const r2 = await api("DELETE", `/menu/${items[0].id}`, { token: t });
  const r3 = await api("POST", "/menu", { token: t, body: { restaurant_id: restId, name: "Injected Dish", price: "1" } });
  check([r1.status, r2.status, r3.status].every((s) => s === 403), `API: other owner PATCH/DELETE/POST all 403 (${r1.status}/${r2.status}/${r3.status})`);
  await ctx.close();
});

/* ---------------------------------------------------------------- */
await step("Customer browses, searches and filters restaurants", async () => {
  const page = globalThis.custPage;
  await page.goto(FE + "/restaurants.html");
  await page.waitForFunction(() => document.querySelectorAll("#results .r-card").length >= 3);
  check(true, "listing shows all restaurants");
  await page.fill("#r-q", "spice garden " + run);
  await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("1 restaurant"));
  check(await page.locator("#results .r-card h3").textContent() === restName, "search narrows to the matching restaurant");
  check(new URL(page.url()).searchParams.get("q") === "spice garden " + run, "search term kept in the URL");
  await page.fill("#r-q", "");
  await page.click(`#cuisine-chips .chip[data-cuisine="Beverages"]`);
  await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("1 restaurant"));
  check((await page.textContent("#results .r-card h3")).startsWith("Brew & Bites"), "cuisine chip filters results");
  check(await page.locator("#results .badge--closed").count() === 1, "closed restaurant shows Closed badge");
  await page.click(`#cuisine-chips .chip[data-cuisine=""]`);
  await page.check("#r-open");
  await page.waitForFunction(() => !document.body.innerText.includes("Brew & Bites"));
  check(true, "'Open now only' hides the closed restaurant");
  await page.uncheck("#r-open");
  await page.selectOption("#r-sort", "name:desc");
  await page.waitForFunction(() => document.querySelector("#results .r-card"));
  await page.fill("#r-q", "zzzz-nothing");
  await page.locator("#results .empty", { hasText: "No restaurants match" }).waitFor();
  check(true, "empty state shown for no matches");
  await page.click("#clear");
  await page.waitForFunction(() => document.querySelectorAll("#results .r-card").length >= 3);
  check(true, "'Clear filters' restores results");

  // XSS probe: stored HTML must render as text and never execute
  const xss = await page.evaluate(() => window.__xss);
  const html = await page.locator("#results").innerHTML();
  check(xss === undefined, "no script executed from stored HTML in names");
  check(html.includes("&lt;img src=x onerror=window.__xss=1&gt;"), "malicious restaurant name is escaped in the DOM");
  await page.screenshot({ path: `${SHOTS}/04-restaurants.png` });
});

await step("Customer searches dishes and filters by price/diet", async () => {
  const page = globalThis.custPage;
  await page.goto(FE + "/restaurants.html?tab=dishes");
  await page.waitForFunction(() => document.querySelectorAll("#results .dish").length >= 12);
  check(await page.locator("#results .dish .dish__rest").first().isVisible(), "dish cards show their restaurant");
  await page.fill("#d-q", "samosa"); await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("1 dish"));
  check(true, "dish search finds Samosa");
  await page.fill("#d-q", "bulk dish");
  await page.fill("#d-min", "100"); await page.fill("#d-max", "130");
  await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("4 dishes"));
  check(true, "price range 100-130 returns the 4 matching bulk dishes (₹100,110,120,130)");
  await page.check("#d-veg");
  await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("2 dishes"));
  check(true, "vegetarian filter narrows to 2");
  await page.selectOption("#d-sort", "price:desc");
  await page.waitForFunction(() => document.querySelector("#results .dish .price")?.textContent.includes("130"));
  check(true, "sort by price high→low puts ₹130 first");
  await page.fill("#d-min", "500"); await page.fill("#d-max", "100");
  await page.locator("#result-count", { hasText: "Minimum price is higher" }).waitFor();
  check(true, "min > max handled gracefully with a message (no API error)");
});

await step("Customer views restaurant page + menu (category, price, sold out, pagination)", async () => {
  const page = globalThis.custPage;
  await page.goto(`${FE}/restaurant.html?id=${restId}`);
  await page.locator(".rest-hero h1").waitFor();
  check((await page.textContent(".rest-hero h1")) === restName, "restaurant details rendered");
  check((await page.textContent(".rest-hero .facts")).includes("9:00 AM – 10:30 PM"), "opening hours formatted for humans");
  check(await page.locator(".rest-hero .media img").count() === 1, "cover photo displayed");
  await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 12);
  check(await page.locator("#pagination button[data-p='2']:not([aria-label])").count() === 1, "menu paginates (17 items, 12 per page)");
  await page.click("#pagination button[data-p='2']");
  await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 5);
  check(true, "page 2 shows the remaining 5 items");
  await page.click("#category-chips .chip:has-text('Starters')");
  await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 2);
  check(true, "category chip filters to Starters (Samosa, Chicken Tikka)");
  check(await page.locator(".dish.is-soldout", { hasText: "Chicken Tikka" }).count() === 1, "sold-out dish is marked");
  check(await page.locator(".dish", { hasText: "Samosa" }).locator(".diet--veg").count() === 1, "veg mark shown on vegetarian dish");
  await page.check("#m-avail");
  await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 1);
  check(true, "'Hide sold out' removes the sold-out dish");
  await page.uncheck("#m-avail"); await page.click("#category-chips .chip:has-text('All')");
  await page.fill("#m-min", "200"); await page.fill("#m-max", "260");
  await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 1);
  check((await page.textContent("#menu-grid .dish h3")).includes("Paneer"), "price filter ₹200-260 returns only Paneer Butter Masala");
  check(await page.locator("#manage-link").isHidden(), "customer does not see 'Manage this menu'");
  await page.goto(FE + "/restaurant.html?id=99999999");
  await page.locator("#rest-error .empty", { hasText: "couldn't find" }).waitFor();
  check(true, "unknown restaurant shows a friendly not-found state");
  await page.goto(FE + `/restaurant.html?id=${restId}`); await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length === 12);
  await page.screenshot({ path: `${SHOTS}/05-restaurant.png`, fullPage: true });
});

await step("Owner sees 'Manage this menu' on their own public page", async () => {
  const page = globalThis.ownerPage;
  await page.goto(`${FE}/restaurant.html?id=${restId}`);
  await page.locator("#manage-link:not(.hidden)").waitFor();
  check(true, "owner gets a manage link on their restaurant page");
  await page.goto(FE + "/owner-dashboard.html");
  await page.locator(".manage-card", { hasText: restName }).waitFor();
  check((await page.locator(".manage-card", { hasText: restName }).textContent()).includes("17 dishes"), "owner dashboard shows 17 dishes");
  const sw = page.locator(".manage-card", { hasText: "Brew & Bites" }).locator("[data-open]");
  check(!(await sw.isChecked()), "closed restaurant switch is off");
  await page.locator(".manage-card", { hasText: "Brew & Bites" }).locator(".switch").click();
  await toast(page, "is now open");
  check(true, "owner toggles restaurant open from the dashboard");
  await page.screenshot({ path: `${SHOTS}/06-owner-dashboard.png` });
});

/* ---------------------------------------------------------------- */
await step("Profile: update, avatar upload, password change, logout, login", async () => {
  const page = globalThis.custPage;
  await page.goto(FE + "/profile.html");
  await page.waitForFunction(() => document.querySelector("#full_name").value.length > 0);
  await page.fill("#full_name", "Rohan K. Gupta"); await page.fill("#phone", "98765 43210");
  await page.click("#profile-form button[type=submit]"); await toast(page, "Profile saved");
  await page.reload(); await page.waitForFunction(() => document.querySelector("#full_name").value.includes("K."));
  check((await page.inputValue("#phone")) === "98765 43210", "profile changes persisted after reload");
  await page.fill("#phone", "abc"); await page.click("#profile-form button[type=submit]");
  await page.locator("#profile-form .field-error").waitFor();
  check(true, "invalid phone shows field error from API");
  await page.fill("#phone", "98765 43210");
  await page.setInputFiles("#avatar-file", IMG_FOOD);
  await page.locator("#avatar-slot img.avatar--lg").waitFor();
  await page.locator("#site-header img.avatar").waitFor();
  check(/\/uploads\/avatars\/.+\.png$/.test(await page.getAttribute("#avatar-slot img", "src")), "avatar uploaded; shown in profile and header");
  await page.fill("#current_password", "WrongPass1"); await page.fill("#new_password", "Newpass123"); await page.click("#password-form button[type=submit]");
  await page.locator("#password-form .form-error", { hasText: "incorrect" }).waitFor();
  check(true, "wrong current password rejected");
  await page.fill("#current_password", PW); await page.click("#password-form button[type=submit]"); await toast(page, "Password updated");
  check(true, "password changed");

  await page.click("#logout-btn");
  await page.waitForURL(/login\.html\?loggedout=1/);
  check((await sessionOf(page)) === null, "logout clears the stored token");
  check(await page.locator("#login-notice", { hasText: "logged out" }).isVisible(), "logout notice shown");
  await page.goto(FE + "/profile.html");
  await page.waitForURL(/login\.html\?next=profile\.html/);
  check(true, "protected page unreachable after logout");

  await page.fill("#email", customer.email); await page.fill("#password", PW); await page.click("#login-form button[type=submit]");
  await page.locator("#login-form .form-error", { hasText: "Incorrect email or password" }).waitFor();
  check(true, "old password no longer works; generic error shown");
  await page.fill("#password", "Newpass123"); await page.click("#login-form button[type=submit]");
  await page.waitForURL(/profile\.html$/);
  check(true, "login with new password honours ?next= and returns to profile");
});

await step("Expired / forged tokens are handled", async () => {
  const ctx = await newCtx();
  await ctx.addInitScript((s) => { try { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("campusbite.session", JSON.stringify(s)); sessionStorage.setItem("seeded", "1"); } } catch (e) {} }, { token: "forged.token.value", user: { id: 1, role: "CUSTOMER", full_name: "Fake User", email: "f@x.edu" }, expires_at: Date.now() + 3600e3 });
  const page = await ctx.newPage();
  await page.goto(FE + "/profile.html");
  await page.waitForURL(/login\.html\?expired=1/);
  await page.locator("#login-notice", { hasText: "session expired" }).waitFor();
  check((await sessionOf(page)) === null, "server-rejected token → session cleared and user sent to login");
  await ctx.close();
  const ctx2 = await newCtx();
  await ctx2.addInitScript((s) => { try { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("campusbite.session", JSON.stringify(s)); sessionStorage.setItem("seeded", "1"); } } catch (e) {} }, { token: "x.y.z", user: { id: 1, role: "CUSTOMER", full_name: "A B", email: "a@b.edu" }, expires_at: Date.now() - 1000 });
  const p2 = await ctx2.newPage(); await p2.goto(FE + "/dashboard.html");
  await p2.waitForURL(/login\.html\?next=dashboard\.html/);
  check(true, "client-side expiry (expires_at in the past) also forces login");
  await ctx2.close();
});

await step("Open-redirect protection on ?next=", async () => {
  const ctx = await newCtx(); const page = await ctx.newPage();
  await page.goto(FE + "/login.html?next=" + encodeURIComponent("https://evil.example/phish"));
  await page.fill("#email", customer.email); await page.fill("#password", "Newpass123"); await page.click("#login-form button[type=submit]");
  await page.waitForURL("**/dashboard.html");
  check(new URL(page.url()).origin === FE, "external ?next= ignored; user lands on own dashboard");
  await ctx.close();
});

await step("Security: CORS, headers, rate limiting, error shape", async () => {
  const pre = await fetch(API + "/restaurants", { method: "OPTIONS", headers: { Origin: "http://localhost:5500", "Access-Control-Request-Method": "GET" } });
  check(pre.headers.get("access-control-allow-origin") === "http://localhost:5500", "CORS allows the configured frontend origin");
  const evil = await fetch(API + "/restaurants", { method: "OPTIONS", headers: { Origin: "https://evil.example", "Access-Control-Request-Method": "GET" } });
  check(!evil.headers.get("access-control-allow-origin"), "CORS does not allow an unknown origin");
  const h = await fetch(API + "/health");
  check(h.headers.get("x-content-type-options") === "nosniff" && h.headers.get("x-frame-options") === "DENY", "security headers present");
  check((await h.json()).database === "connected", "/health reports database connected");
  const codes = [];
  for (let i = 0; i < 14; i++) codes.push((await api("POST", "/auth/login", { body: { email: "nobody@campus.edu", password: "Nope-pass1" } })).status);
  check(codes.includes(429), `login brute-force throttled (statuses: ${[...new Set(codes)].join(",")})`);
  const throttled = await fetch(API + "/auth/login", { method: "POST", headers: { "Content-Type": "application/json", Origin: "http://localhost:5500" }, body: JSON.stringify({ email: "nobody@campus.edu", password: "x" }) });
  const tb = await throttled.json();
  check(throttled.status === 429 && tb.error.code === "rate_limited" && throttled.headers.get("access-control-allow-origin") === "http://localhost:5500", "429 uses the standard error shape and still carries CORS headers");
});

await step("Responsive layout (mobile 390px)", async () => {
  const ctx = await newCtx({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 }); const page = await ctx.newPage();
  await page.goto(FE + "/index.html"); await page.waitForFunction(() => !document.querySelector("#open-grid .skeleton"));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check(!overflow, "home page has no horizontal overflow at 390px");
  check(await page.locator(".nav-toggle").isVisible(), "hamburger menu visible on mobile");
  await page.click(".nav-toggle"); check(await page.locator(".nav-links").isVisible(), "hamburger opens the nav");
  await page.click(".nav-toggle");
  await page.screenshot({ path: `${SHOTS}/07-home-mobile.png` });
  await page.goto(`${FE}/restaurant.html?id=${restId}`); await page.waitForFunction(() => document.querySelectorAll("#menu-grid .dish").length > 0);
  check(!(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)), "restaurant page has no horizontal overflow at 390px");
  await page.screenshot({ path: `${SHOTS}/08-restaurant-mobile.png` });
  await ctx.close();
});

await step("Home page with data (desktop)", async () => {
  const ctx = await newCtx(); const page = await ctx.newPage();
  await page.goto(FE + "/index.html"); await page.waitForFunction(() => document.querySelectorAll("#open-grid .r-card").length >= 1);
  check(await page.locator("#fresh:not(.hidden) .fresh-item").count() > 0, "'Fresh on the menu' panel populated from /menu");
  check(await page.locator("#cuisine-chips .chip").count() >= 2, "cuisine chips populated");
  await page.click(".mode-switch button[data-mode=dishes]"); await page.fill("#hero-q", "paneer"); await page.press("#hero-q", "Enter");
  await page.waitForURL(/restaurants\.html\?tab=dishes&q=paneer/);
  await page.waitForFunction(() => document.querySelector("#result-count").textContent.startsWith("1 dish"));
  check(true, "hero search in Dishes mode deep-links to dish results");
  await page.goto(FE + "/index.html"); await page.waitForFunction(() => document.querySelectorAll("#open-grid .r-card").length >= 1);
  await page.screenshot({ path: `${SHOTS}/09-home.png`, fullPage: true });
  await ctx.close();
});

await step("Owner deletes restaurant (cascade) from the UI", async () => {
  const page = globalThis.ownerPage;
  await page.goto(`${FE}/owner-restaurant.html?id=${restId}`);
  await page.locator("#danger-card:not(.hidden)").waitFor();
  await page.click("#delete-btn");
  await page.click(".modal [data-act=yes]");
  await page.waitForURL("**/owner-dashboard.html");
  const gone = await api("GET", `/restaurants/${restId}`);
  const items = await api("GET", `/menu?restaurant_id=${restId}`);
  check(gone.status === 404 && items.body.total === 0, "restaurant and all its menu items are gone");
});

check(consoleProblems.length === 0, "no JS errors or CSP violations in any page" + (consoleProblems.length ? ": " + consoleProblems.slice(0, 5).join(" | ") : ""));
await browser.close();
console.log(`\n==== ${passed} checks passed, ${failures.length} failed ====`);
failures.forEach((f) => console.log(" -", f));
process.exit(failures.length ? 1 : 0);
