(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const user = auth.require(["RESTAURANT_OWNER"]);
  if (!user) return;
  ui.renderChrome("owner");

  const id = parseInt(ui.params().get("id"), 10) || null;
  const form = $("#rest-form");
  let restaurant = null;

  const flash = (type, msg) => sessionStorage.setItem("campusbite.flash", JSON.stringify({ type, msg }));
  const nullIfEmpty = (v) => (v && v.trim() ? v.trim() : null);

  function fill(r) {
    restaurant = r;
    ["name", "cuisine_type", "description", "address", "phone"].forEach((k) => (form.elements[k].value = r[k] || ""));
    form.elements.opening_time.value = (r.opening_time || "").slice(0, 5);
    form.elements.closing_time.value = (r.closing_time || "").slice(0, 5);
    form.elements.is_open.checked = r.is_open;
    $("#open-label").textContent = r.is_open ? "Open for orders" : "Closed";
    $("#rest-preview").innerHTML = ui.mediaHtml(r.image_url, r.name, r.cuisine_type);
    $("#menu-summary").textContent = r.item_count + (r.item_count === 1 ? " dish on the menu" : " dishes on the menu");
    $("#menu-link").href = "owner-menu.html?restaurant_id=" + r.id;
    document.title = "Edit " + r.name + " | CampusBite";
  }

  form.elements.is_open.addEventListener("change", (e) => { $("#open-label").textContent = e.target.checked ? "Open for orders" : "Closed"; });

  api.get("/restaurants/cuisines").then((list) => {
    const base = ["North Indian", "South Indian", "Chinese", "Italian", "Fast food", "Beverages", "Desserts", "Healthy"];
    $("#cuisines").innerHTML = [...new Set([...list, ...base])].map((c) => '<option value="' + ui.esc(c) + '"></option>').join("");
  }).catch(() => {});

  async function init() {
    if (!id) return;
    $("#form-title").textContent = "Edit restaurant";
    $("#save-btn").textContent = "Save changes";
    try {
      const r = await api.get("/restaurants/" + id);
      if (r.owner_id !== user.id) { flash("error", "You can only manage your own restaurants."); location.replace("owner-dashboard.html"); return; }
      fill(r);
      ["image-card", "menu-card", "danger-card"].forEach((s) => $("#" + s).classList.remove("hidden"));
    } catch (e) {
      flash("error", e.status === 404 ? "That restaurant no longer exists." : ui.apiMessage(e));
      location.replace("owner-dashboard.html");
    }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    ui.clearFormErrors(form);
    if (!form.reportValidity()) return;
    const body = {
      name: form.elements.name.value.trim(),
      cuisine_type: form.elements.cuisine_type.value.trim(),
      description: nullIfEmpty(form.elements.description.value),
      address: form.elements.address.value.trim(),
      phone: nullIfEmpty(form.elements.phone.value),
      opening_time: form.elements.opening_time.value || null,
      closing_time: form.elements.closing_time.value || null,
      is_open: form.elements.is_open.checked,
    };
    const btn = $("#save-btn");
    ui.setBusy(btn, true, "Saving");
    try {
      if (id) {
        fill(await api.patch("/restaurants/" + id, body));
        ui.toast("Restaurant saved", "success");
      } else {
        const r = await api.post("/restaurants", body);
        flash("success", r.name + " is live. Add a cover photo and your menu next.");
        location.href = "owner-restaurant.html?id=" + r.id;
        return;
      }
    } catch (err) { ui.showFormError(form, err); }
    ui.setBusy(btn, false);
  });

  $("#rest-image").addEventListener("change", async (e) => {
    const file = e.target.files[0]; e.target.value = "";
    if (!file || !id) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) return ui.toast("Choose a JPEG, PNG or WebP image.", "error");
    if (file.size > 5 * 1024 * 1024) return ui.toast("That image is over 5 MB. Choose a smaller one.", "error");
    ui.toast("Uploading photo…");
    try { fill(await api.upload("/restaurants/" + id + "/image", file)); ui.toast("Cover photo updated", "success"); }
    catch (err) { ui.toast(ui.apiMessage(err), "error"); }
  });

  $("#delete-btn").addEventListener("click", async () => {
    const ok = await ui.confirm({ title: "Delete " + (restaurant ? restaurant.name : "this restaurant") + "?", message: "This permanently deletes the restaurant, its categories and all of its menu items. This can't be undone.", confirmLabel: "Delete restaurant", danger: true });
    if (!ok) return;
    try { await api.del("/restaurants/" + id); flash("success", "Restaurant deleted."); location.href = "owner-dashboard.html"; }
    catch (err) { ui.toast(ui.apiMessage(err), "error"); }
  });

  init();
})();
