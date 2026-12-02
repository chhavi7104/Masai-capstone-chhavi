(function () {
  const { ui, auth } = CB;
  const $ = ui.$;
  ui.renderChrome("register");

  if (auth.getUser()) { location.replace(auth.homeFor(auth.getUser().role)); return; }

  const form = $("#register-form");
  const wanted = ui.params().get("role");
  const radio = wanted && form.querySelector('input[name=role][value="' + wanted + '"]');
  if (radio) radio.checked = true;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    ui.clearFormErrors(form);
    if (!form.reportValidity()) return;
    const pw = form.elements.password.value;
    if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) {
      $(".form-error", form).textContent = "Your password needs at least one letter and one number.";
      return;
    }
    const payload = {
      role: form.elements.role.value,
      full_name: form.elements.full_name.value.trim(),
      email: form.elements.email.value.trim(),
      phone: form.elements.phone.value.trim() || null,
      password: pw,
    };
    const btn = $("button[type=submit]", form);
    ui.setBusy(btn, true, "Creating account");
    try {
      const user = await auth.register(payload);
      sessionStorage.setItem("campusbite.flash", JSON.stringify({
        type: "success",
        msg: user.role === "RESTAURANT_OWNER" ? "Welcome to CampusBite! Add your first restaurant to get started." : "Welcome to CampusBite, " + user.full_name.split(" ")[0] + "!",
      }));
      location.href = auth.homeFor(user.role);
    } catch (err) {
      ui.setBusy(btn, false);
      ui.showFormError(form, err);
    }
  });
})();
