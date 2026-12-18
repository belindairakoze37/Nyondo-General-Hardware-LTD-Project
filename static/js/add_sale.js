(() => {
  "use strict";

  const form = document.getElementById("add-sale-form");
  if (!form) return;

  document.querySelectorAll(".sale-message.success").forEach((message) => {
    window.setTimeout(() => {
      message.classList.add("is-dismissing");
      window.setTimeout(() => message.remove(), 250);
    }, 10000);
  });

  const product = document.getElementById("id_product");
  const customer = document.getElementById("id_customer");
  const quantity = document.getElementById("quantity-sold");
  const sellingPrice = document.getElementById("id_unit_selling_price");
  const distance = document.getElementById("id_distance_km");
  const amountPaid = document.getElementById("id_amount_paid");
  const paymentMethod = document.getElementById("id_payment_method");
  const dueDate = document.getElementById("id_due_date");
  const fullyPaid = document.getElementById("id_is_fully_paid");
  const submitButton = document.getElementById("save-sale-button");

  const byId = (id) => document.getElementById(id);
  const priceNumber = (input) => {
    const parsed = Number.parseFloat(input?.value || "0");
    return Number.isFinite(parsed) ? parsed : 0;
  };
  const formatMoney = (value) => `UGX ${new Intl.NumberFormat("en-UG", {
    maximumFractionDigits: 2,
  }).format(value || 0)}`;

  function selectedOption(select) {
    return select?.selectedOptions?.[0] || null;
  }

  function updateProductFields() {
    const option = selectedOption(product);
    if (!option?.value) {
      if (sellingPrice) sellingPrice.value = "";
      const cost = byId("id_unit_cost_price");
      if (cost) cost.value = "";
      return;
    }

    if (sellingPrice) sellingPrice.value = option.dataset.selling || "";
    const cost = byId("id_unit_cost_price");
    if (cost && option.dataset.cost !== undefined) cost.value = option.dataset.cost;
  }

  function updateStockState(available, amount) {
    const indicator = byId("stock-indicator");
    const summaryStock = byId("summary-stock");
    const summaryStockText = byId("summary-stock-text");
    const over = amount > available;
    const remaining = available - amount;

    if (indicator) {
      indicator.classList.toggle("in-stock", !over && available > 0);
      indicator.classList.toggle("low-stock", over || available <= 0);
      indicator.textContent = over
        ? `Only ${available.toLocaleString("en-UG")} available. Reduce the quantity to continue.`
        : `${available.toLocaleString("en-UG")} available${amount > 0 ? ` · ${remaining.toLocaleString("en-UG")} will remain after this sale` : ""}.`;
    }

    if (summaryStock && summaryStockText) {
      summaryStock.hidden = false;
      summaryStock.classList.toggle("is-low", over || available <= 0);
      summaryStockText.textContent = over
        ? `Quantity exceeds stock (${available} available)`
        : `${available} units available`;
    }

    if (quantity) {
      quantity.max = String(available);
      quantity.setCustomValidity(over ? `Only ${available} items are available.` : "");
    }
  }

  function updateSummary() {
    const option = selectedOption(product);
    const hasProduct = Boolean(option?.value);
    const empty = byId("summary-empty");
    const content = byId("summary-content");
    const stockCard = byId("summary-stock");

    if (!hasProduct) {
      if (empty) empty.hidden = false;
      if (content) content.hidden = true;
      if (stockCard) stockCard.hidden = true;
      const indicator = byId("stock-indicator");
      if (indicator) {
        indicator.classList.remove("in-stock", "low-stock");
        indicator.textContent = "Select a product to check available stock.";
      }
      byId("transport-preview").textContent = "Select a product to calculate delivery.";
      return;
    }

    if (empty) empty.hidden = true;
    if (content) content.hidden = false;

    const qty = Math.max(0, Number.parseInt(quantity?.value || "0", 10) || 0);
    const unit = priceNumber(sellingPrice) || Number.parseFloat(option.dataset.selling || "0") || 0;
    const subtotal = qty * unit;
    const km = priceNumber(distance);
    // Mirror the existing add_sale view. The server remains the authority on save.
    const transport = km <= 10 && subtotal >= 500000 ? 0 : 30000;
    const total = subtotal + transport;
    const paid = fullyPaid?.checked ? total : Math.max(0, priceNumber(amountPaid));
    const balance = Math.max(0, total - paid);
    const stock = Number.parseInt(option.dataset.stock || "0", 10) || 0;
    const customerName = selectedOption(customer)?.textContent?.trim() || "Walk-in Customer";
    const productName = option.textContent.replace(/\s*\(\d+\s+available\)\s*$/, "").trim();

    byId("summary-customer").textContent = customerName;
    byId("summary-product").textContent = productName;
    byId("summary-quantity").textContent = qty.toLocaleString("en-UG");
    byId("summary-unit-price").textContent = formatMoney(unit);
    byId("summary-subtotal").textContent = formatMoney(subtotal);
    byId("summary-transport").textContent = formatMoney(transport);
    byId("summary-total").textContent = formatMoney(total);
    byId("summary-paid").textContent = formatMoney(paid);

    const balanceValue = byId("summary-balance");
    balanceValue.textContent = formatMoney(balance);
    balanceValue.classList.toggle("balance-ok", balance <= 0);
    balanceValue.classList.toggle("balance-due", balance > 0);

    const state = byId("summary-payment-state");
    const chosenDueDate = dueDate?.value ? new Date(`${dueDate.value}T23:59:59`) : null;
    const isOverdue = balance > 0 && chosenDueDate && chosenDueDate < new Date();
    state.classList.toggle("paid", balance <= 0);
    state.textContent = balance <= 0 ? "Fully paid" : isOverdue ? "Payment overdue" : "Pending payment";
    balanceValue.classList.toggle("balance-overdue", Boolean(isOverdue));

    const distanceLabel = byId("transport-preview");
    distanceLabel.textContent = transport === 0
      ? "No charge for this sale under the current delivery rule."
      : `${formatMoney(transport)} under the current delivery rule.`;

    updateStockState(stock, qty);
  }

  customer?.addEventListener("change", updateSummary);
  product?.addEventListener("change", () => {
    updateProductFields();
    updateSummary();
  });
  [quantity, distance, amountPaid, paymentMethod, dueDate, fullyPaid].forEach((input) => {
    input?.addEventListener("input", updateSummary);
    input?.addEventListener("change", updateSummary);
  });
  paymentMethod?.addEventListener("change", () => {
    const dueField = document.querySelector(".due-date-field");
    if (dueField) dueField.hidden = paymentMethod.value !== "credit";
  });

  if (customer) customer.required = true;
  if (product) product.required = true;
  if (paymentMethod) paymentMethod.required = true;
  if (quantity) {
    quantity.required = true;
    quantity.min = "1";
    quantity.addEventListener("input", () => quantity.setCustomValidity(""));
  }

  updateProductFields();
  updateSummary();
  if (paymentMethod) paymentMethod.dispatchEvent(new Event("change"));

  form.addEventListener("submit", (event) => {
    updateSummary();
    if (!form.reportValidity()) {
      event.preventDefault();
      return;
    }
    if (submitButton) {
      submitButton.disabled = true;
      const label = submitButton.querySelector("span:nth-child(2)");
      if (label) label.textContent = "Saving sale…";
    }
  });
})();
