(() => {
    const form = document.querySelector(".supplier-credit-payment-form");
    if (!form) {
        return;
    }

    const paymentInput = form.querySelector('input[name="payment"]');
    const paymentField = form.querySelector(".payment-amount-field");
    const errorElement = form.querySelector("#payment-amount-error");
    const preview = form.querySelector(".payment-preview");
    const currentBalanceOutput = form.querySelector("[data-preview-current]");
    const paymentOutput = form.querySelector("[data-preview-payment]");
    const newBalanceOutput = form.querySelector("[data-preview-new]");
    const previewDescription = form.querySelector("[data-preview-description]");
    const submitButton = form.querySelector("[data-payment-submit]");
    const submitLabel = form.querySelector("[data-payment-submit-label]");
    const currentBalance = Number(form.dataset.currentBalance);
    const formatAmount = new Intl.NumberFormat(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });
    let submitted = false;

    if (
        !paymentInput ||
        !paymentField ||
        !errorElement ||
        !preview ||
        !submitButton ||
        !submitLabel ||
        !Number.isFinite(currentBalance)
    ) {
        return;
    }

    const money = (amount) => `UGX ${formatAmount.format(amount)}`;

    const updatePreview = () => {
        const rawAmount = paymentInput.value.trim();
        const paymentAmount = rawAmount === "" ? 0 : Number(rawAmount);
        const isEmpty = rawAmount === "";
        let errorMessage = "";

        if (paymentInput.validity.badInput || !Number.isFinite(paymentAmount)) {
            errorMessage = "Enter a valid payment amount.";
        } else if (!isEmpty && paymentAmount <= 0) {
            errorMessage = "Enter a payment amount greater than zero.";
        } else if (!isEmpty && paymentAmount > currentBalance) {
            errorMessage = "Payment amount cannot exceed the remaining balance.";
        } else if (!isEmpty && paymentInput.validity.stepMismatch) {
            errorMessage = "Enter an amount with no more than two decimal places.";
        }

        const safePayment = Number.isFinite(paymentAmount) ? paymentAmount : 0;
        const newBalance = isEmpty
            ? currentBalance
            : Math.max(currentBalance - safePayment, 0);

        if (currentBalanceOutput) {
            currentBalanceOutput.textContent = money(currentBalance);
        }
        if (paymentOutput) {
            paymentOutput.textContent = money(safePayment);
        }
        if (newBalanceOutput) {
            newBalanceOutput.textContent = money(newBalance);
        }

        errorElement.textContent = errorMessage;
        paymentField.classList.toggle("has-error", Boolean(errorMessage));
        preview.classList.toggle("is-invalid", Boolean(errorMessage));
        preview.classList.toggle("is-empty", isEmpty && !errorMessage);
        if (previewDescription) {
            previewDescription.textContent = isEmpty
                ? "Enter an amount to preview your updated balance."
                : "Estimated balance after this payment.";
        }
        paymentInput.setAttribute("aria-invalid", errorMessage ? "true" : "false");
        submitButton.disabled =
            isEmpty ||
            Boolean(errorMessage) ||
            paymentInput.validity.valid === false ||
            submitted;
    };

    paymentInput.addEventListener("input", updatePreview);

    form.addEventListener("submit", (event) => {
        updatePreview();
        if (paymentInput.validity.valid === false || submitButton.disabled || submitted) {
            event.preventDefault();
            paymentInput.focus();
            return;
        }

        submitted = true;
        submitButton.disabled = true;
        submitLabel.textContent = "Saving Payment...";
    });

    updatePreview();
})();
