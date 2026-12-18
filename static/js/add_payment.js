(() => {
  "use strict";

  const form = document.getElementById("payment-form");
  if (!form) return;

  const saleSelect = document.getElementById("payment-sale");
  const amountInput = document.getElementById("payment-amount");
  const saveButton = document.getElementById("save-payment");
  const amountError = document.getElementById("amount-error");
  const infoGrid = document.getElementById("sale-info");
  const summary = document.querySelector(".summary-content");
  const summaryEmpty = document.getElementById("summary-empty");
  const state = document.getElementById("payment-state");
  const remainingRow = document.querySelector(".summary-remaining");

  const fields = {
    sale: document.getElementById("info-sale"),
    customer: document.getElementById("info-customer"),
    contact: document.getElementById("info-contact"),
    product: document.getElementById("info-product"),
    date: document.getElementById("info-date"),
    due: document.getElementById("info-due"),
    total: document.getElementById("info-total"),
    paid: document.getElementById("info-paid"),
    balance: document.getElementById("info-balance"),
  };
  const totals = {
    total: document.getElementById("summary-total"),
    paid: document.getElementById("summary-paid"),
    balance: document.getElementById("summary-balance"),
    amount: document.getElementById("summary-amount"),
    remaining: document.getElementById("summary-remaining"),
  };

  let selectedAmounts = null;

  function toCents(value) {
    const match = String(value || "").trim().match(/^(\d+)(?:\.(\d{1,2}))?$/);
    if (!match) return null;
    return BigInt(match[1]) * 100n + BigInt((match[2] || "").padEnd(2, "0") || "0");
  }

  function money(cents) {
    const whole = cents / 100n;
    const remainder = String(cents % 100n).padStart(2, "0");
    const grouped = new Intl.NumberFormat("en-UG", { maximumFractionDigits: 0 }).format(Number(whole));
    return `UGX ${grouped}.${remainder}`;
  }

  function setText(element, value) {
    if (element) element.textContent = value;
  }

  function clearValidation() {
    amountError.hidden = true;
    amountError.textContent = "";
    amountInput.removeAttribute("aria-invalid");
    state.className = "payment-state";
  }

  function validateAmount() {
    clearValidation();
    const raw = amountInput.value.trim();
    if (!selectedAmounts) return { valid: false, cents: null };

    const amount = toCents(raw);
    if (!raw || amount === null || amount <= 0n) {
      amountError.textContent = "Enter a valid amount greater than UGX 0.00.";
      amountError.hidden = false;
      amountInput.setAttribute("aria-invalid", "true");
      state.textContent = "Enter a valid payment amount to preview the balance.";
      state.classList.add("is-invalid");
      totals.amount.textContent = "UGX 0.00";
      totals.remaining.textContent = "—";
      return { valid: false, cents: null };
    }
    if (amount > selectedAmounts.balance) {
      amountError.textContent = "This payment is greater than the outstanding balance.";
      amountError.hidden = false;
      amountInput.setAttribute("aria-invalid", "true");
      state.textContent = "Reduce the amount to the outstanding balance or less.";
      state.classList.add("is-invalid");
      totals.amount.textContent = money(amount);
      totals.remaining.textContent = "—";
      return { valid: false, cents: amount };
    }
    return { valid: true, cents: amount };
  }

  function refreshPreview() {
    const option = saleSelect.selectedOptions[0];
    selectedAmounts = null;
    remainingRow.classList.remove("is-settled");

    if (!option || !option.value) {
      infoGrid.classList.add("is-empty");
      summary.classList.add("is-empty");
      summaryEmpty.hidden = false;
      setText(document.getElementById("maximum-amount"), "Select a sale");
      setText(state, "Choose a sale and enter an amount.");
      setText(totals.amount, "UGX 0.00");
      setText(totals.remaining, "UGX 0.00");
      clearValidation();
      saveButton.disabled = true;
      return;
    }

    const data = option.dataset;
    const total = toCents(data.total);
    const paid = toCents(data.paid);
    const balance = toCents(data.balance);
    if (total === null || paid === null || balance === null) return;

    selectedAmounts = { total, paid, balance };
    infoGrid.classList.remove("is-empty");
    summary.classList.remove("is-empty");
    summaryEmpty.hidden = true;

    setText(fields.sale, `#${option.value}`);
    setText(fields.customer, data.customer || "Walk-in Customer");
    setText(fields.contact, data.contact || "Contact not recorded");
    setText(fields.product, data.product || "—");
    setText(fields.date, data.date || "—");
    setText(fields.due, data.due || "Not set");
    setText(fields.total, money(total));
    setText(fields.paid, money(paid));
    setText(fields.balance, money(balance));
    setText(totals.total, money(total));
    setText(totals.paid, money(paid));
    setText(totals.balance, money(balance));
    setText(document.getElementById("maximum-amount"), money(balance));
    updateAmount();
  }

  function updateAmount() {
    if (!selectedAmounts) return;
    const result = validateAmount();
    saveButton.disabled = !result.valid;
    if (!result.valid) return;

    const remaining = selectedAmounts.balance - result.cents;
    setText(totals.amount, money(result.cents));
    setText(totals.remaining, money(remaining));
    if (remaining === 0n) {
      remainingRow.classList.add("is-settled");
      state.textContent = "This payment will fully settle the sale after it is saved.";
      state.classList.add("is-full");
    } else {
      remainingRow.classList.remove("is-settled");
      state.textContent = "The sale will remain partially paid after this payment.";
      state.classList.add("is-partial");
    }
  }

  saleSelect.addEventListener("change", () => {
    amountInput.value = "";
    refreshPreview();
  });
  amountInput.addEventListener("input", updateAmount);
  form.addEventListener("submit", (event) => {
    const result = validateAmount();
    if (!saleSelect.value || !result.valid) {
      event.preventDefault();
      if (!saleSelect.value) saleSelect.focus();
      else amountInput.focus();
      return;
    }
    saveButton.disabled = true;
    saveButton.querySelector("span").textContent = "Saving payment…";
  });

  refreshPreview();
  updateAmount();
})();
