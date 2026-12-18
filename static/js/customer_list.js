(() => {
  "use strict";

  const dialog = document.getElementById("customer-delete-dialog");
  const customerName = document.getElementById("customer-delete-name");
  const cancelButton = document.getElementById("cancel-customer-delete");
  const confirmButton = document.getElementById("confirm-customer-delete");
  const deleteButtons = document.querySelectorAll("[data-open-delete]");
  let pendingForm = null;
  let processing = false;

  if (!dialog || !customerName || !cancelButton || !confirmButton) return;

  function resetModal() {
    pendingForm = null;
    processing = false;
    dialog.removeAttribute("aria-busy");
    cancelButton.disabled = false;
    confirmButton.disabled = false;
    confirmButton.querySelector("span").textContent = "Yes, Delete";
  }

  deleteButtons.forEach((button) => {
    button.addEventListener("click", () => {
      if (processing) return;
      pendingForm = button.closest("form");
      if (!pendingForm) return;
      customerName.textContent = button.dataset.customerName || "this customer";

      if (typeof dialog.showModal === "function") {
        dialog.showModal();
        cancelButton.focus();
      }
    });
  });

  cancelButton.addEventListener("click", () => {
    if (processing) return;
    dialog.close();
  });

  dialog.addEventListener("click", (event) => {
    if (event.target === dialog && !processing) dialog.close();
  });

  dialog.addEventListener("cancel", (event) => {
    if (processing) {
      event.preventDefault();
      return;
    }
    resetModal();
  });

  dialog.addEventListener("close", resetModal);

  confirmButton.addEventListener("click", () => {
    if (processing || !pendingForm) return;
    processing = true;
    dialog.setAttribute("aria-busy", "true");
    cancelButton.disabled = true;
    confirmButton.disabled = true;
    confirmButton.querySelector("span").textContent = "Deleting…";
    pendingForm.dataset.modalConfirmed = "true";

    if (typeof pendingForm.requestSubmit === "function") {
      pendingForm.requestSubmit();
    } else {
      pendingForm.submit();
    }
  });

  document.querySelectorAll(".customer-delete-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (form.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      if (form.dataset.modalConfirmed !== "true") {
        event.preventDefault();
        const button = form.querySelector("[data-open-delete]");
        if (button) button.click();
        return;
      }

      delete form.dataset.modalConfirmed;
      form.dataset.submitting = "true";
      const trigger = form.querySelector("[data-open-delete]");
      if (trigger) trigger.disabled = true;
    });
  });
})();
