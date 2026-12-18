(() => {
  "use strict";

  const page = document.querySelector(".edit-sale-page");
  const form = document.getElementById("edit-sale-form");
  if (!page || !form) return;

  const field = (name) => document.getElementById(`id_${name}`);
  const product = field("product");
  const quantity = field("quantity_sold");
  const price = field("unit_selling_price");
  const distance = field("distance_km");
  const amountPaid = field("amount_paid");
  const dueDate = field("due_date");
  const originalQuantity = Number.parseInt(page.dataset.originalQuantity || "0", 10) || 0;
  const originalProduct = page.dataset.originalProduct || "";
  const button = document.getElementById("update-sale-button");

  const money = (amount) => `UGX ${new Intl.NumberFormat("en-UG", {
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0)}`;
  const number = (input) => {
    const value = Number.parseFloat(input?.value || "0");
    return Number.isFinite(value) ? value : 0;
  };

  ["customer", "product", "quantity_sold", "unit_selling_price"].forEach((name) => {
    const input = field(name);
    if (input) input.required = true;
  });
  if (quantity) {
    quantity.type = "number";
    quantity.min = "1";
    quantity.step = "1";
  }
  if (price) {
    price.type = "number";
    price.min = "0.01";
    price.step = "0.01";
  }
  const cost = field("unit_cost_price");
  if (cost) {
    cost.type = "number";
    cost.min = "0.01";
    cost.step = "0.01";
  }
  [distance, amountPaid].forEach((input) => {
    if (!input) return;
    input.type = "number";
    input.min = "0";
    input.step = "0.01";
  });

  function updatePreview() {
    const option = product?.selectedOptions?.[0];
    const selectedProduct = Boolean(option?.value);
    const productName = selectedProduct ? option.textContent.replace(/\s*\(\d+ available for this edit\)\s*$/, "").trim() : "Select a product";
    const available = Number.parseInt(option?.dataset.stock || "0", 10) || 0;
    const qty = Math.max(0, Number.parseInt(quantity?.value || "0", 10) || 0);
    const unitPrice = number(price);
    const subtotal = qty * unitPrice;
    const km = number(distance);
    // This preview mirrors the current edit view's delivery rule. The server recalculates on save.
    const transport = km <= 10 && subtotal >= 500000 ? 0 : 30000;
    const total = subtotal + transport;
    const paid = number(amountPaid);
    const balance = total - paid;
    const due = dueDate?.value || "";
    const today = new Date();
    const todayLocal = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    const overdue = balance > 0 && due && due < todayLocal;
    const status = balance <= 0 ? "Paid" : overdue ? "Overdue" : paid > 0 ? "Partially Paid" : "Pending Payment";

    document.getElementById("edit-summary-product").textContent = productName;
    document.getElementById("edit-summary-quantity").textContent = qty.toLocaleString("en-UG");
    document.getElementById("edit-summary-unit-price").textContent = money(unitPrice);
    document.getElementById("edit-summary-subtotal").textContent = money(subtotal);
    document.getElementById("edit-summary-transport").textContent = money(transport);
    document.getElementById("edit-summary-total").textContent = money(total);
    document.getElementById("edit-summary-paid").textContent = money(paid);
    const balanceEl = document.getElementById("edit-summary-balance");
    balanceEl.textContent = money(balance);
    balanceEl.classList.toggle("balance-clear", balance <= 0);
    balanceEl.classList.toggle("balance-due", balance > 0 && !overdue);
    balanceEl.classList.toggle("balance-overdue", overdue);
    const statusEl = document.getElementById("edit-summary-status");
    statusEl.textContent = status;
    statusEl.className = `status-badge ${balance <= 0 ? "paid" : overdue ? "overdue" : paid > 0 ? "partial" : "pending"}`;

    document.getElementById("edit-stock-product").textContent = productName;
    document.getElementById("edit-stock-available").textContent = selectedProduct ? `${available.toLocaleString("en-UG")} units` : "—";
    document.getElementById("edit-stock-new-quantity").textContent = qty.toLocaleString("en-UG");
    const adjustment = document.getElementById("edit-stock-adjustment");
    const difference = qty - originalQuantity;
    adjustment.textContent = !selectedProduct || option.value !== originalProduct || difference === 0
      ? (selectedProduct && option.value !== originalProduct ? `Restore ${originalQuantity}; deduct ${qty}` : "No change")
      : difference > 0 ? `Deduct ${difference} more` : `Return ${Math.abs(difference)}`;
    const stockFeedback = document.getElementById("edit-stock-feedback");
    if (quantity) {
      quantity.max = String(available);
      quantity.setCustomValidity(selectedProduct && qty > available ? `Only ${available} units are available for this sale.` : "");
    }
    stockFeedback.textContent = selectedProduct
      ? `${available.toLocaleString("en-UG")} units available for this edit${qty ? `; ${Math.max(available - qty, 0).toLocaleString("en-UG")} would remain` : ""}.`
      : "Select a product to see stock available for this edit.";
  }

  [product, quantity, price, distance, amountPaid, dueDate].forEach((input) => {
    input?.addEventListener("input", updatePreview);
    input?.addEventListener("change", updatePreview);
  });
  updatePreview();

  form.addEventListener("submit", (event) => {
    if (!form.reportValidity()) {
      event.preventDefault();
      return;
    }
    if (button) {
      button.disabled = true;
      button.querySelector("span").textContent = "Updating sale…";
    }
  });
})();
