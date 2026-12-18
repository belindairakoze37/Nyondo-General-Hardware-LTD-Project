(() => {
  const filterForm = document.querySelector(".payment-filter-form");
  filterForm?.querySelectorAll("select").forEach((select) => {
    select.addEventListener("change", () => filterForm.requestSubmit());
  });
})();
