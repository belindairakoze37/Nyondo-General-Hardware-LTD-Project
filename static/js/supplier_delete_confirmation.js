(function () {
  const dialog = document.querySelector(".supplier-delete-dialog");
  const supplierName = dialog && dialog.querySelector("[data-delete-supplier-name]");
  const confirmLink = dialog && dialog.querySelector(".supplier-delete-confirm");

  if (!dialog || !supplierName || !confirmLink) {
    console.error("Supplier delete confirmation dialog is missing required elements.");
    return;
  }

  document.addEventListener("click", function (event) {
    const target = event.target;
    const deleteLink = target instanceof Element
      ? target.closest(".supplier-action-delete")
      : null;

    if (!deleteLink) return;

    const name = deleteLink.dataset.supplierName || "this supplier";

    if (typeof dialog.showModal !== "function") {
      if (!window.confirm(`Are you sure you want to delete this supplier "${name}"?`)) {
        event.preventDefault();
      }
      return;
    }

    event.preventDefault();
    supplierName.textContent = name;
    confirmLink.href = deleteLink.href;
    dialog.showModal();
  });

  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) dialog.close();
  });
})();
