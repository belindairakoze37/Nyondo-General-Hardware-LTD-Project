(() => {
  "use strict";

  const dialog = document.getElementById("delete-customer-dialog");
  const openButton = document.getElementById("open-delete-dialog");
  const cancelButton = document.getElementById("cancel-delete");
  const deleteForm = document.getElementById("confirm-delete-form");
  const updateForm = document.getElementById("customer-edit-form");
  const updateButton = document.getElementById("update-customer-button");
  const deleteButton = document.getElementById("confirm-delete");

  if (dialog && openButton && cancelButton && deleteForm) {
    openButton.addEventListener("click", () => {
      if (typeof dialog.showModal === "function") {
        dialog.showModal();
        cancelButton.focus();
      } else {
        const shouldDelete = window.confirm(
          "Are you sure you want to delete this customer? Related sales or deposit records will prevent deletion.",
        );
        if (shouldDelete) deleteForm.requestSubmit();
      }
    });

    cancelButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    deleteForm.addEventListener("submit", () => {
      if (deleteButton) {
        deleteButton.disabled = true;
        deleteButton.textContent = "Deleting…";
      }
    });
  }

  if (updateForm && updateButton) {
    updateForm.addEventListener("submit", () => {
      updateButton.disabled = true;
      updateButton.querySelector("span").textContent = "Saving changes…";
    });
  }
})();
