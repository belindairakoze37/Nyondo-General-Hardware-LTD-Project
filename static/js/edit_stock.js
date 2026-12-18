(function () {
  const page = document.querySelector(".edit-stock-page");
  if (!page) return;

  const form = page.querySelector(".stock-edit-workspace");
  if (!form) return;

  const field = function (name) {
    return form.elements.namedItem(name);
  };

  const paymentMethod = field("payment_method");
  const paymentButtons = page.querySelectorAll(".stock-payment-option");
  const creditDateField = page.querySelector("[data-credit-date-field]");
  const creditDateInput = field("credit_due_date");
  const paidField = field("is_paid");
  const productField = field("product_name");
  const unitField = field("unit");
  const quantityField = field("quantity");
  const costField = field("unit_cost");
  const priceField = field("selling_price");
  const clearCreditDateWhenHidden = page.dataset.clearCreditDateWhenHidden === "true";

  const output = {
    product: page.querySelector("#stock-summary-product"),
    quantity: page.querySelector("#stock-summary-quantity"),
    unit: page.querySelector("#stock-summary-unit"),
    cost: page.querySelector("#stock-summary-cost"),
    price: page.querySelector("#stock-summary-price"),
    costValue: page.querySelector("#stock-summary-cost-value"),
    potentialProfit: page.querySelector("#stock-summary-potential-profit"),
    sellingValue: page.querySelector("#stock-summary-selling-value"),
    margin: page.querySelector("#stock-summary-margin"),
    paymentMethod: page.querySelector("#stock-summary-payment-method"),
    paymentStatus: page.querySelector("#stock-summary-payment-status"),
  };

  function numberFrom(input) {
    if (!input) return 0;
    const value = Number(String(input.value || "").replace(/,/g, "").trim());
    return Number.isFinite(value) ? value : 0;
  }

  function formatNumber(value) {
    const safeValue = Number.isFinite(value) && !Object.is(value, -0) ? value : 0;
    return new Intl.NumberFormat("en-US", {
      maximumFractionDigits: 2,
    }).format(safeValue);
  }

  function formatMoney(value) {
    return "UGX " + formatNumber(value);
  }

  function selectedLabel(select, emptyLabel) {
    if (select && !select.value && emptyLabel) return emptyLabel;
    if (!select || select.selectedIndex < 0) return "—";
    const option = select.options[select.selectedIndex];
    return option ? option.text.trim() : "—";
  }

  function updateCreditDate() {
    if (creditDateField && paymentMethod) {
      const hasCreditDateError = creditDateField.querySelector(".field-error");
      creditDateField.hidden = paymentMethod.value !== "credit" && !hasCreditDateError;
      if (creditDateField.hidden && clearCreditDateWhenHidden && creditDateInput) {
        creditDateInput.value = "";
      }
    }
  }

  function updatePaymentButtons() {
    paymentButtons.forEach(function (button) {
      button.setAttribute(
        "aria-pressed",
        String(Boolean(paymentMethod && paymentMethod.value === button.dataset.paymentValue))
      );
    });
  }

  function updateSummary() {
    const quantity = numberFrom(quantityField);
    const unitCost = numberFrom(costField);
    const sellingPrice = numberFrom(priceField);
    const stockValueAtCost = quantity * unitCost;
    const potentialProfit = quantity * (sellingPrice - unitCost);
    const valueAtSellingPrice = quantity * sellingPrice;
    const profitMargin = sellingPrice === 0
      ? 0
      : ((sellingPrice - unitCost) / sellingPrice) * 100;

    if (output.product && productField) {
      output.product.textContent = selectedLabel(
        productField,
        page.dataset.emptyProductLabel
      );
    }
    if (output.quantity) output.quantity.textContent = formatNumber(quantity);
    if (output.unit && unitField) {
      output.unit.textContent = selectedLabel(unitField, "units").toLowerCase();
    }
    if (output.cost) output.cost.textContent = formatMoney(unitCost);
    if (output.price) output.price.textContent = formatMoney(sellingPrice);
    if (output.costValue) output.costValue.textContent = formatMoney(stockValueAtCost);
    if (output.potentialProfit) output.potentialProfit.textContent = formatMoney(potentialProfit);
    if (output.sellingValue) output.sellingValue.textContent = formatMoney(valueAtSellingPrice);
    if (output.margin) output.margin.textContent = profitMargin.toFixed(1) + "%";
    if (output.paymentMethod) output.paymentMethod.textContent = selectedLabel(paymentMethod);

    if (output.paymentStatus && paidField) {
      output.paymentStatus.textContent = paidField.checked ? "Paid" : "Unpaid";
      output.paymentStatus.classList.toggle("is-paid", paidField.checked);
      output.paymentStatus.classList.toggle("is-unpaid", !paidField.checked);
    }
  }

  if (paymentMethod && page.dataset.defaultPayment && !paymentMethod.value) {
    paymentMethod.value = page.dataset.defaultPayment;
  }
  if (unitField && page.dataset.defaultUnit && !unitField.value) {
    unitField.value = page.dataset.defaultUnit;
  }

  document.documentElement.classList.add("js-enabled");
  if (paymentMethod) {
    paymentMethod.tabIndex = -1;
    paymentMethod.addEventListener("change", function () {
      updatePaymentButtons();
      updateCreditDate();
      updateSummary();
    });
  }

  paymentButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      if (!paymentMethod) return;
      paymentMethod.value = button.dataset.paymentValue;
      paymentMethod.dispatchEvent(new Event("change", { bubbles: true }));
    });
  });

  [productField, unitField, quantityField, costField, priceField, paidField].forEach(function (input) {
    if (!input) return;
    input.addEventListener("input", updateSummary);
    input.addEventListener("change", updateSummary);
  });

  updatePaymentButtons();
  updateCreditDate();
  updateSummary();
})();
