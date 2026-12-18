(() => {
  const customerSelect = document.getElementById("id_customer_name");
  const saleSelect = document.getElementById("id_sale");
  const amountInput = document.getElementById("id_amount");
  const balanceCard = document.getElementById("deposit-balance-card");
  const salesDataElement = document.getElementById("deposit-sale-options");
  if (!customerSelect || !saleSelect || !amountInput || !balanceCard || !salesDataElement) return;

  let sales = [];
  try {
    sales = JSON.parse(salesDataElement.textContent);
  } catch (_) {
    return;
  }

  const originalSale = String(balanceCard.dataset.originalSale || "");
  const savedAmount = Number(balanceCard.dataset.savedAmount || 0);
  const currentNode = document.getElementById("balance-current");
  const savedNode = document.getElementById("balance-saved");
  const newNode = document.getElementById("balance-new");
  const afterNode = document.getElementById("balance-after-value");
  const money = (value) => `UGX ${new Intl.NumberFormat("en-UG", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number.isFinite(value) ? value : 0)}`;

  const populateSales = (keepSelected = true) => {
    const selectedBefore = keepSelected ? saleSelect.value : "";
    const customerId = String(customerSelect.value || "");
    saleSelect.replaceChildren(new Option("Select a sale", ""));
    sales
      .filter((sale) => String(sale.customer_id || "") === customerId)
      .forEach((sale) => {
        const option = new Option(sale.label, String(sale.id));
        option.dataset.balance = String(sale.balance_due || 0);
        saleSelect.add(option);
      });
    if ([...saleSelect.options].some((option) => option.value === selectedBefore)) {
      saleSelect.value = selectedBefore;
    }
    updateBalance();
  };

  const updateBalance = () => {
    const selectedOption = saleSelect.selectedOptions[0];
    const targetId = selectedOption?.value || "";
    const currentBalance = Number(selectedOption?.dataset.balance || 0);
    const newAmount = Number(amountInput.value || 0);
    const sameSale = targetId === originalSale;
    const savedForTarget = sameSale ? savedAmount : 0;
    const after = currentBalance + savedForTarget - newAmount;
    currentNode.textContent = money(currentBalance);
    savedNode.textContent = sameSale ? money(savedAmount) : `${money(savedAmount)} (original sale)`;
    newNode.textContent = money(newAmount);
    afterNode.textContent = money(after);
    afterNode.parentElement.classList.toggle("balance-negative", after < 0);
  };

  customerSelect.addEventListener("change", () => populateSales(false));
  saleSelect.addEventListener("change", updateBalance);
  amountInput.addEventListener("input", updateBalance);
  populateSales(true);
})();
