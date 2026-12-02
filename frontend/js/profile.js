(function () {
  const { ui, api, auth } = CB;
  const $ = ui.$;
  const sessionUser = auth.require();
  if (!sessionUser) return;
  ui.renderChrome("profile");

  const ROLE = { CUSTOMER: "Customer", RESTAURANT_OWNER: "Restaurant owner", DELIVERY_PARTNER: "Delivery partner", ADMIN: "Admin" };
  const pForm = $("#profile-form"), pwForm = $("#password-form");

  function render(u) {
    $("#avatar-slot").innerHTML = u.profile_picture_url
      ? '<img class="avatar avatar--lg" src="' + ui.esc(ui.assetUrl(u.profile_picture_url)) + '" alt="Your profile photo">'
      : '<span class="avatar avatar--lg" aria-hidden="true">' + ui.esc(ui.initials(u.full_name)) + "</span>";
    $("#p-name").textContent = u.full_name;
    $("#p-role").textContent = ROLE[u.role] || u.role;
    $("#p-email").textContent = u.email;
    $("#p-since").textContent = new Date(u.created_at).toLocaleDateString("en-IN", { year: "numeric", month: "long", day: "numeric" });
    $("#avatar-remove").classList.toggle("hidden", !u.profile_picture_url);
    pForm.elements.full_name.value = u.full_name;
    $("#email").value = u.email;
    pForm.elements.phone.value = u.phone || "";
  }

  function refreshNav(u) { auth.updateUser(u); ui.renderChrome("profile"); }

  render(sessionUser);
  api.get("/users/me").then((u) => { auth.updateUser(u); render(u); }).catch((e) => ui.toast(ui.apiMessage(e), "error"));

  pForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    ui.clearFormErrors(pForm);
    if (!pForm.reportValidity()) return;
    const btn = $("button[type=submit]", pForm);
    ui.setBusy(btn, true, "Saving");
    try {
      const u = await api.patch("/users/me", { full_name: pForm.elements.full_name.value.trim(), phone: pForm.elements.phone.value.trim() || null });
      render(u); refreshNav(u); ui.toast("Profile saved", "success");
    } catch (err) { ui.showFormError(pForm, err); }
    finally { ui.setBusy(btn, false); }
  });

  pwForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    ui.clearFormErrors(pwForm);
    if (!pwForm.reportValidity()) return;
    const np = pwForm.elements.new_password.value;
    if (!/[A-Za-z]/.test(np) || !/\d/.test(np)) { $(".form-error", pwForm).textContent = "Your new password needs at least one letter and one number."; return; }
    const btn = $("button[type=submit]", pwForm);
    ui.setBusy(btn, true, "Updating");
    try {
      await api.post("/users/me/password", { current_password: pwForm.elements.current_password.value, new_password: np });
      pwForm.reset(); ui.toast("Password updated", "success");
    } catch (err) { ui.showFormError(pwForm, err); }
    finally { ui.setBusy(btn, false); }
  });

  $("#avatar-file").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) return ui.toast("Choose a JPEG, PNG or WebP image.", "error");
    if (file.size > 5 * 1024 * 1024) return ui.toast("That image is over 5 MB. Choose a smaller one.", "error");
    ui.toast("Uploading photo…");
    try { const u = await api.upload("/users/me/avatar", file); render(u); refreshNav(u); ui.toast("Photo updated", "success"); }
    catch (err) { ui.toast(ui.apiMessage(err), "error"); }
  });

  $("#avatar-remove").addEventListener("click", async () => {
    if (!(await ui.confirm({ title: "Remove your photo?", message: "Your initials will be shown instead.", confirmLabel: "Remove photo", danger: true }))) return;
    try { const u = await api.del("/users/me/avatar"); render(u); refreshNav(u); ui.toast("Photo removed", "success"); }
    catch (err) { ui.toast(ui.apiMessage(err), "error"); }
  });

  $("#logout-all").addEventListener("click", () => auth.logout());
})();
