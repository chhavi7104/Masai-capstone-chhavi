(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner");

  const rid = parseInt(ui.params().get("restaurant_id"), 10);
  const state = { q: "", cat: "", page: 1 };
  let restaurant = null, cats = [];

  const flash = (type, msg) => sessionStorage.setItem("campusbite.flash", JSON.stringify({ type, msg }));
  const leave = (msg) => { flash("error", msg); location.replace("owner-dashboard.html"); };

  /* ---------------- categories ---------------- */
  function renderCategories() {
    $("#cat-list").innerHTML = cats.length ? cats.map((c) =>
      '<li data-id="' + c.id + '"><span class="grow">' + ui.esc(c.name) + '</span><button type="button" class="btn btn--ghost btn--sm" data-act="rename" aria-label="Rename ' + ui.esc(c.name) + '">Rename</button>' +
      '<button type="button" class="btn btn--danger-outline btn--sm" data-act="delete" aria-label="Delete ' + ui.esc(c.name) + '">Delete</button></li>').join("")
      : '<li class="muted">No categories yet. Add one above to group your dishes.</li>';
    $("#i-cat").innerHTML = '<option value="">All</option>' + cats.map((c) => '<option value="' + c.id + '">' + ui.esc(c.name) + "</option>").join("");
    $("#i-cat").value = state.cat;
  }
  async function loadCategories() { cats = await api.get("/categories", { restaurant_id: rid }); renderCategories(); }

  $("#cat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#cat-error"); err.textContent = "";
    const input = $("#cat-name");
    if (!input.reportValidity()) return;
    try {
      await api.post("/categories", { restaurant_id: rid, name: input.value.trim(), display_order: cats.length });
      input.value = ""; await loadCategories(); ui.toast("Category added", "success");
    } catch (e2) { err.textContent = ui.apiMessage(e2); }
  });

  $("#cat-list").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-act]"); if (!btn) return;
    const cat = cats.find((c) => c.id === Number(btn.closest("li").dataset.id));
    if (btn.dataset.act === "rename") {
      const m = ui.modal({ title: "Rename category", html: '<form id="rn-form" novalidate><p class="form-error" role="alert"></p><div class="field"><label for="rn-name">Name</label><input class="input" id="rn-name" name="name" minlength="2" maxlength="60" required value="' + ui.esc(cat.name) + '"></div>' +
        '<div class="modal-actions"><button type="button" class="btn btn--ghost" data-close>Cancel</button><button type="submit" class="btn btn--primary">Save</button></div></form>' });
      const f = $("#rn-form", m.el);
      $("[data-close]", m.el).addEventListener("click", m.close);
      f.addEventListener("submit", async (ev) => {
        ev.preventDefault(); ui.clearFormErrors(f);
        if (!f.reportValidity()) return;
        try { await api.patch("/categories/" + cat.id, { name: f.elements.name.value.trim() }); m.close(); await loadCategories(); loadItems(); ui.toast("Category renamed", "success"); }
        catch (er) { ui.showFormError(f, er); }
      });
    } else {
      if (!(await ui.confirm({ title: "Delete \"" + cat.name + "\"?", message: "Dishes in this category are kept and become uncategorized.", confirmLabel: "Delete category", danger: true }))) return;
      try { await api.del("/categories/" + cat.id); if (state.cat === String(cat.id)) state.cat = ""; await loadCategories(); loadItems(); ui.toast("Category deleted", "success"); }
      catch (er) { ui.toast(ui.apiMessage(er), "error"); }
    }
  });

  /* ---------------- items ---------------- */
  function row(d) {
    return '<div class="item-row" data-id="' + d.id + '"><div class="thumb">' + ui.mediaHtml(d.image_url, d.name, d.category_name) + "</div>" +
      '<div><h4><span class="diet ' + (d.is_vegetarian ? "diet--veg" : "diet--nonveg") + '" role="img" aria-label="' + (d.is_vegetarian ? "Vegetarian" : "Non-vegetarian") + '"></span> ' + ui.esc(d.name) + "</h4>" +
      '<p class="muted">' + ui.money(d.price) + " &middot; " + ui.esc(d.category_name || "Uncategorized") + (d.prep_time_minutes ? " &middot; " + d.prep_time_minutes + " min" : "") + "</p></div>" +
      '<div class="actions"><label class="switch"><input type="checkbox" data-avail' + (d.is_available ? " checked" : "") + '><span class="track"></span><span data-avail-label>' + (d.is_available ? "Available" : "Sold out") + "</span></label>" +
      '<button type="button" class="btn btn--outline btn--sm" data-act="edit">Edit</button><button type="button" class="btn btn--danger-outline btn--sm" data-act="delete">Delete</button></div></div>';
  }

  let seq = 0, items = [];
  async function loadItems() {
    const mine = ++seq, box = $("#item-list");
    box.innerHTML = '<div class="skeleton" aria-hidden="true"></div>';
    try {
      const d = await api.get("/menu", { restaurant_id: rid, q: state.q, category_id: state.cat, sort_by: "name", order: "asc", page: state.page, page_size: 10 });
      if (mine !== seq) return;
      items = d.items;
      box.innerHTML = d.items.length ? d.items.map(row).join("")
        : '<div class="toolbar--pad">' + ui.emptyState("🍛", state.q || state.cat ? "No items match" : "No dishes yet", state.q || state.cat ? "Try a different search or category." : "Add your first food item to start building the menu.") + "</div>";
      ui.renderPagination($("#pagination"), d.page, d.pages, (n) => { state.page = n; loadItems(); });
    } catch (e) {
      if (mine !== seq) return;
      box.innerHTML = '<div class="toolbar--pad">' + ui.emptyState("😕", "Couldn't load items", ui.apiMessage(e), '<button class="btn btn--dark" id="retry">Try again</button>') + "</div>";
      $("#retry").addEventListener("click", loadItems);
    }
  }

  const debounced = ui.debounce(loadItems, 300);
  $("#i-q").addEventListener("input", (e) => { state.q = e.target.value.trim(); state.page = 1; debounced(); });
  $("#i-cat").addEventListener("change", (e) => { state.cat = e.target.value; state.page = 1; loadItems(); });

  $("#item-list").addEventListener("change", async (e) => {
    const box = e.target.closest("[data-avail]"); if (!box) return;
    const rowEl = box.closest("[data-id]"), want = box.checked;
    box.disabled = true;
    try {
      const d = await api.patch("/menu/" + rowEl.dataset.id + "/availability", { is_available: want });
      $("[data-avail-label]", rowEl).textContent = d.is_available ? "Available" : "Sold out";
      ui.toast(d.name + (d.is_available ? " is available again" : " marked sold out"), "success");
    } catch (err) { box.checked = !want; ui.toast(ui.apiMessage(err), "error"); }
    finally { box.disabled = false; }
  });

  $("#item-list").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-act]"); if (!btn) return;
    const item = items.find((i) => i.id === Number(btn.closest("[data-id]").dataset.id));
    if (btn.dataset.act === "edit") return itemModal(item);
    if (!(await ui.confirm({ title: "Delete \"" + item.name + "\"?", message: "This removes the dish and its photo from your menu.", confirmLabel: "Delete item", danger: true }))) return;
    try { await api.del("/menu/" + item.id); ui.toast("Item deleted", "success"); loadItems(); }
    catch (err) { ui.toast(ui.apiMessage(err), "error"); }
  });

  function itemModal(item) {
    const editing = !!item, v = item || { is_available: true, is_vegetarian: false };
    const catOptions = '<option value="">Uncategorized</option>' + cats.map((c) => '<option value="' + c.id + '"' + (v.category_id === c.id ? " selected" : "") + ">" + ui.esc(c.name) + "</option>").join("");
    const m = ui.modal({
      title: editing ? "Edit food item" : "Add food item",
      html: '<form id="item-form" novalidate><p class="form-error" role="alert"></p>' +
        '<div class="field"><label for="f-name">Name</label><input class="input" id="f-name" name="name" minlength="2" maxlength="120" required value="' + ui.esc(v.name || "") + '"></div>' +
        '<div class="grid-2"><div class="field"><label for="f-price">Price (₹)</label><input class="input" id="f-price" name="price" type="number" min="0.01" max="100000" step="0.01" inputmode="decimal" required value="' + (v.price != null ? ui.esc(v.price) : "") + '"></div>' +
        '<div class="field"><label for="f-cat">Category</label><select class="select" id="f-cat" name="category_id">' + catOptions + "</select></div></div>" +
        '<div class="field"><label for="f-desc">Description</label><textarea class="textarea" id="f-desc" name="description" maxlength="500">' + ui.esc(v.description || "") + "</textarea></div>" +
        '<div class="grid-2"><div class="field"><label for="f-prep">Prep time (minutes)</label><input class="input" id="f-prep" name="prep_time_minutes" type="number" min="1" max="240" step="1" value="' + (v.prep_time_minutes || "") + '"></div>' +
        '<div class="field"><label for="f-img">Photo</label><input class="input" id="f-img" name="image" type="file" accept="image/png,image/jpeg,image/webp"></div></div>' +
        '<div class="row"><label class="check"><input type="checkbox" name="is_vegetarian"' + (v.is_vegetarian ? " checked" : "") + '> Vegetarian</label>' +
        '<label class="check"><input type="checkbox" name="is_available"' + (v.is_available ? " checked" : "") + '> Available now</label></div>' +
        '<div class="modal-actions"><button type="button" class="btn btn--ghost" data-close>Cancel</button><button type="submit" class="btn btn--primary">' + (editing ? "Save changes" : "Add item") + "</button></div></form>",
    });
    const f = $("#item-form", m.el);
    $("[data-close]", m.el).addEventListener("click", m.close);
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault(); ui.clearFormErrors(f);
      if (!f.reportValidity()) return;
      const file = f.elements.image.files[0];
      if (file && (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 5 * 1024 * 1024)) { $(".form-error", f).textContent = "Photo must be a JPEG, PNG or WebP image under 5 MB."; return; }
      const body = {
        name: f.elements.name.value.trim(), price: f.elements.price.value,
        category_id: f.elements.category_id.value ? Number(f.elements.category_id.value) : null,
        description: f.elements.description.value.trim() || null,
        prep_time_minutes: f.elements.prep_time_minutes.value ? Number(f.elements.prep_time_minutes.value) : null,
        is_vegetarian: f.elements.is_vegetarian.checked, is_available: f.elements.is_available.checked,
      };
      const btn = $("button[type=submit]", f);
      ui.setBusy(btn, true, "Saving");
      try {
        const saved = editing ? await api.patch("/menu/" + item.id, body) : await api.post("/menu", Object.assign({ restaurant_id: rid }, body));
        if (file) {
          try { await api.upload("/menu/" + saved.id + "/image", file); }
          catch (upErr) { ui.toast("Item saved, but the photo couldn't be uploaded: " + ui.apiMessage(upErr), "error"); }
        }
        m.close(); ui.toast(editing ? "Item updated" : "Item added", "success"); loadItems();
      } catch (err) { ui.setBusy(btn, false); ui.showFormError(f, err); }
    });
  }
  $("#add-item").addEventListener("click", () => itemModal(null));

  /* ---------------- init ---------------- */
  (async function init() {
    if (!rid) return leave("Choose a restaurant first.");
    try {
      restaurant = await api.get("/restaurants/" + rid);
    } catch (e) { return leave(e.status === 404 ? "That restaurant no longer exists." : ui.apiMessage(e)); }
    if (restaurant.owner_id !== user.id) return leave("You can only manage your own restaurants.");
    document.title = "Menu: " + restaurant.name + " | CampusBite";
    $("#menu-title").textContent = restaurant.name;
    $("#menu-sub").textContent = "Categories and dishes customers see on your page.";
    $("#public-link").href = "restaurant.html?id=" + rid;
    try { await loadCategories(); } catch (e) { ui.toast(ui.apiMessage(e), "error"); }
    loadItems();
  })();
})();
