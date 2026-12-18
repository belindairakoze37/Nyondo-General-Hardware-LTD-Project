(() => {
  "use strict";

  const form = document.getElementById("add-customer-form");
  const submitButton = document.getElementById("submit-customer-button");
  if (!form || !submitButton) return;

  form.addEventListener("submit", () => {
    submitButton.disabled = true;
    submitButton.querySelector("span").textContent = "Registering customer…";
  });
})();
