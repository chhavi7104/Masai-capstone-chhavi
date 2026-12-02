(function () {
  const { ui, auth } = CB;
  const user = auth.require(["CUSTOMER"]);
  if (!user) return;
  ui.renderChrome("orders");
  ui.$("#subnav").innerHTML = ui.subnav("addresses", ui.CUSTOMER_SUBNAV);
  CB.addr.mount(ui.$("#root"), { selectable: false });
})();
