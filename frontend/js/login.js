(function () {
  const { ui, auth } = CB;
  const $ = ui.$;
  ui.renderChrome("login");

  const p = ui.params();
  const note = $("#login-notice");
  const msg = p.get("expired") ? "Your session expired. Please log in again." : p.get("loggedout") ? "You've been logged out." : "";
  if (msg) { note.textContent = msg; note.classList.remove("hidden"); }

  const existing = auth.getUser();
  if (existing && !p.get("expired")) { location.replace(auth.homeFor(existing.role)); return; }

  const form = $("#login-form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    ui.clearFormErrors(form);
    const email = form.elements.email.value.trim();
    const password = form.elements.password.value;
    if (!email || !password) { $(".form-error", form).textContent = "Enter your email and password."; return; }
    const btn = $("button[type=submit]", form);
    ui.setBusy(btn, true, "Logging in");
    try {
      const user = await auth.login(email, password);
      location.href = auth.safeNext(p.get("next")) || auth.homeFor(user.role);
    } catch (err) {
      ui.setBusy(btn, false);
      ui.showFormError(form, err);
    }
  });
})();
