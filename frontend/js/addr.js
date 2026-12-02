/* Delivery-address manager, used on the checkout page (selectable) and the addresses page. */
(function () {
  const CB = (window.CB = window.CB || {});
  const { ui, api } = CB;

  function formHtml(a, user) {
    const v = a || { recipient_name: user.full_name, phone: user.phone || "", label: "", address_line: "", landmark: "", pincode: "" };
    const val = (x) => ui.esc(x == null ? "" : x);
    return '<form id="addr-form" novalidate><p class="form-error" role="alert"></p>' +
      '<div class="grid-2"><div class="field"><label for="a-label">Label</label><input class="input" id="a-label" name="label" minlength="2" maxlength="30" required placeholder="Hostel, Home, Department" value="' + val(v.label) + '"></div>' +
      '<div class="field"><label for="a-name">Recipient name</label><input class="input" id="a-name" name="recipient_name" minlength="2" maxlength="100" required value="' + val(v.recipient_name) + '"></div></div>' +
      '<div class="grid-2"><div class="field"><label for="a-phone">Phone</label><input class="input" id="a-phone" name="phone" type="tel" required value="' + val(v.phone) + '"></div>' +
      '<div class="field"><label for="a-pin">Pincode <span class="muted">(optional)</span></label><input class="input" id="a-pin" name="pincode" inputmode="numeric" maxlength="10" value="' + val(v.pincode) + '"></div></div>' +
      '<div class="field"><label for="a-line">Address</label><input class="input" id="a-line" name="address_line" minlength="5" maxlength="255" required placeholder="Block, room, street" value="' + val(v.address_line) + '"></div>' +
      '<div class="field"><label for="a-land">Landmark <span class="muted">(optional)</span></label><input class="input" id="a-land" name="landmark" maxlength="120" placeholder="Near the library" value="' + val(v.landmark) + '"></div>' +
      '<label class="check"><input type="checkbox" name="is_default"' + (v.is_default ? " checked" : "") + '> Use as my default address</label>' +
      '<div class="modal-actions"><button type="button" class="btn btn--ghost" data-close>Cancel</button><button type="submit" class="btn btn--primary">' + (a ? "Save address" : "Add address") + "</button></div></form>";
  }

  /** opts: { selectable: bool, onChange(selectedId, list) } */
  function mount(box, opts) {
    opts = opts || {};
    const user = CB.auth.getUser();
    let list = [], selected = null;

    function render() {
      if (!list.length) {
        box.innerHTML = ui.emptyState("📍", "No saved addresses yet", "Add a delivery address to continue.", '<button type="button" class="btn btn--primary" data-act="add">Add an address</button>');
        return;
      }
      box.innerHTML = '<div class="choices" role="' + (opts.selectable ? "radiogroup" : "list") + '" aria-label="Delivery addresses">' + list.map((a) =>
        '<div class="choice" data-id="' + a.id + '">' + (opts.selectable ? '<input type="radio" name="address" value="' + a.id + '"' + (a.id === selected ? " checked" : "") + ' aria-label="Deliver to ' + ui.esc(a.label) + '">' : "") +
        '<div class="grow"><strong>' + ui.esc(a.label) + "</strong>" + (a.is_default ? ' <span class="badge badge--role">Default</span>' : "") +
        "<small>" + ui.esc(a.recipient_name) + " &middot; " + ui.esc(a.phone) + "</small><small>" + ui.esc(a.address_line) + (a.pincode ? ", " + ui.esc(a.pincode) : "") + "</small>" +
        (a.landmark ? "<small>Landmark: " + ui.esc(a.landmark) + "</small>" : "") + "</div>" +
        '<div class="acts">' + (a.is_default ? "" : '<button type="button" class="btn btn--ghost btn--sm" data-act="default">Make default</button>') +
        '<button type="button" class="btn btn--ghost btn--sm" data-act="edit">Edit</button><button type="button" class="btn btn--danger-outline btn--sm" data-act="delete">Delete</button></div></div>').join("") +
        '</div><p><button type="button" class="btn btn--outline btn--sm" data-act="add">Add another address</button></p>';
    }

    async function reload() {
      try {
        list = await api.get("/addresses");
        if (!list.some((a) => a.id === selected)) selected = (list.find((a) => a.is_default) || list[0] || {}).id || null;
        render();
        if (opts.onChange) opts.onChange(selected, list);
      } catch (e) { box.innerHTML = ui.emptyState("😕", "Couldn't load addresses", ui.apiMessage(e), '<button type="button" class="btn btn--dark" data-act="retry">Try again</button>'); }
    }

    function openForm(address) {
      const m = ui.modal({ title: address ? "Edit address" : "Add address", html: formHtml(address, user) });
      const f = ui.$("#addr-form", m.el);
      ui.$("[data-close]", m.el).addEventListener("click", m.close);
      f.addEventListener("submit", async (e) => {
        e.preventDefault(); ui.clearFormErrors(f);
        if (!f.reportValidity()) return;
        const body = {
          label: f.elements.label.value.trim(), recipient_name: f.elements.recipient_name.value.trim(), phone: f.elements.phone.value.trim(),
          address_line: f.elements.address_line.value.trim(), landmark: f.elements.landmark.value.trim() || null,
          pincode: f.elements.pincode.value.trim() || null, is_default: f.elements.is_default.checked,
        };
        const btn = ui.$("button[type=submit]", f); ui.setBusy(btn, true, "Saving");
        try {
          const saved = address ? await api.patch("/addresses/" + address.id, body) : await api.post("/addresses", body);
          selected = saved.id; m.close(); await reload(); ui.toast("Address saved", "success");
        } catch (err) { ui.setBusy(btn, false); ui.showFormError(f, err); }
      });
    }

    box.addEventListener("change", (e) => {
      if (e.target.name === "address") { selected = Number(e.target.value); if (opts.onChange) opts.onChange(selected, list); }
    });
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-act]"); if (!b) return;
      const row = b.closest("[data-id]"); const a = row && list.find((x) => x.id === Number(row.dataset.id));
      try {
        if (b.dataset.act === "add") openForm(null);
        else if (b.dataset.act === "retry") reload();
        else if (b.dataset.act === "edit") openForm(a);
        else if (b.dataset.act === "default") { await api.patch("/addresses/" + a.id, { is_default: true }); await reload(); ui.toast("Default address updated", "success"); }
        else if (b.dataset.act === "delete") {
          if (!(await ui.confirm({ title: "Delete \"" + a.label + "\"?", message: "Past orders keep their delivery details.", confirmLabel: "Delete address", danger: true }))) return;
          await api.del("/addresses/" + a.id); await reload(); ui.toast("Address deleted", "success");
        }
      } catch (err) { ui.toast(ui.apiMessage(err), "error"); }
    });

    reload();
    return { reload, selectedId: () => selected, list: () => list };
  }

  CB.addr = { mount };
})();
