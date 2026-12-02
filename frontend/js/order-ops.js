/* Role actions on orders (owner + delivery partner). Which buttons appear is decided by the
   server (order.actions); this file only maps an action name to the API call. */
(function () {
  const CB = (window.CB = window.CB || {});
  const { ui, api } = CB;

  const BUTTONS = {
    accept: ["Accept order", "btn--primary"], reject: ["Reject", "btn--danger-outline"],
    prepare: ["Start preparing", "btn--dark"], ready: ["Mark ready for pickup", "btn--dark"], assign: ["Assign delivery partner", "btn--outline"],
    approve_refund: ["Approve refund", "btn--dark"], reject_refund: ["Reject refund", "btn--danger-outline"],
    accept_delivery: ["Accept delivery", "btn--primary"], decline_delivery: ["Decline", "btn--danger-outline"],
    pickup: ["Picked up: start delivery", "btn--primary"], deliver: ["Mark as delivered", "btn--primary"],
  };

  function buttons(actions, small) {
    return (actions || []).filter((a) => BUTTONS[a]).map((a) =>
      '<button type="button" class="btn ' + BUTTONS[a][1] + (small ? " btn--sm" : "") + '" data-op="' + a + '">' + BUTTONS[a][0] + "</button>").join("");
  }

  async function assignDialog(orderId) {
    let partners;
    try { partners = await api.get("/deliveries/partners"); } catch (e) { ui.toast(ui.apiMessage(e), "error"); return false; }
    return new Promise((resolve) => {
      let settled = false; const done = (v) => { if (!settled) { settled = true; resolve(v); } };
      const m = ui.modal({
        title: "Assign a delivery partner",
        html: '<form id="assign-form" novalidate><p class="form-error" role="alert"></p>' + (partners.length
          ? '<div class="choices">' + '<label class="choice"><input type="radio" name="partner" value="" checked><div class="grow"><strong>Pick automatically</strong><small>The partner with the fewest active deliveries</small></div></label>' +
            partners.map((p) => '<label class="choice"><input type="radio" name="partner" value="' + p.id + '"><div class="grow"><strong>' + ui.esc(p.full_name) + "</strong><small>" + p.active_deliveries + " active " + (p.active_deliveries === 1 ? "delivery" : "deliveries") + "</small></div></label>").join("") + "</div>"
          : '<p class="muted">No delivery partners have signed up yet.</p>') +
          '<div class="modal-actions"><button type="button" class="btn btn--ghost" data-close>Cancel</button><button type="submit" class="btn btn--primary"' + (partners.length ? "" : " disabled") + ">Assign</button></div></form>",
      });
      const f = ui.$("#assign-form", m.el);
      ui.$("[data-close]", m.el).addEventListener("click", () => { m.close(); done(false); });
      m.el.addEventListener("mousedown", (e) => { if (e.target === m.el) done(false); });
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        const v = f.elements.partner.value; const btn = ui.$("button[type=submit]", f); ui.setBusy(btn, true, "Assigning");
        try { await api.post("/orders/" + orderId + "/assign", { delivery_partner_id: v ? Number(v) : null }); m.close(); ui.toast("Delivery partner assigned", "success"); done(true); }
        catch (err) { ui.setBusy(btn, false); ui.showFormError(f, err); }
      });
    });
  }

  /** Run one action. `ctx` is the order (owner/delivery object) or, for refund actions, the refund. Resolves true if something changed. */
  async function perform(op, ctx) {
    const oid = ctx.order_id != null ? ctx.order_id : ctx.id; // delivery objects carry order_id; order objects carry id
    const refundId = ctx.refund ? ctx.refund.id : ctx.id;
    try {
      switch (op) {
        case "accept": await api.patch("/orders/" + oid + "/status", { status: "ACCEPTED" }); ui.toast("Order accepted", "success"); return true;
        case "prepare": await api.patch("/orders/" + oid + "/status", { status: "PREPARING" }); ui.toast("Marked as preparing", "success"); return true;
        case "ready": await api.patch("/orders/" + oid + "/status", { status: "READY_FOR_PICKUP" }); ui.toast("Marked ready for pickup", "success"); return true;
        case "reject": {
          const reason = await ui.reasonDialog({ title: "Reject this order?", intro: "The customer will be told why and refunded automatically.", label: "Reason", required: true, min: 3, requiredMessage: "Please give the customer a reason.", confirmLabel: "Reject order", danger: true });
          if (reason === null) return false;
          await api.patch("/orders/" + oid + "/status", { status: "REJECTED", reason }); ui.toast("Order rejected", "success"); return true;
        }
        case "assign": return await assignDialog(oid);
        case "approve_refund":
          if (!(await ui.confirm({ title: "Approve this refund?", message: "The order will be marked refunded and the payment returned to the customer.", confirmLabel: "Approve refund" }))) return false;
          await api.post("/refunds/" + refundId + "/approve"); ui.toast("Refund approved", "success"); return true;
        case "reject_refund": {
          const reason = await ui.reasonDialog({ title: "Reject this refund?", intro: "The customer will see your reason.", label: "Reason for rejecting", required: true, min: 5, requiredMessage: "Please explain why (at least 5 characters).", max: 400, confirmLabel: "Reject refund", danger: true });
          if (reason === null) return false;
          await api.post("/refunds/" + refundId + "/reject", { reason }); ui.toast("Refund rejected", "success"); return true;
        }
        case "accept_delivery": await api.post("/deliveries/" + oid + "/accept"); ui.toast("Delivery accepted", "success"); return true;
        case "decline_delivery": {
          const reason = await ui.reasonDialog({ title: "Decline this delivery?", intro: "The restaurant will assign someone else.", label: "Reason (optional)", confirmLabel: "Decline delivery", danger: true });
          if (reason === null) return false;
          await api.post("/deliveries/" + oid + "/decline", { reason: reason || null }); ui.toast("Delivery declined", "success"); return true;
        }
        case "pickup": await api.patch("/deliveries/" + oid + "/status", { status: "OUT_FOR_DELIVERY" }); ui.toast("On your way!", "success"); return true;
        case "deliver": await api.patch("/deliveries/" + oid + "/status", { status: "DELIVERED" }); ui.toast("Marked as delivered", "success"); return true;
        default: return false;
      }
    } catch (e) { ui.toast(ui.apiMessage(e), "error"); return e.status === 409 || e.status === 404; } // stale view: refresh it
  }

  CB.ops = { buttons, perform };
})();
