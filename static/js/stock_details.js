(function () {
  const toggle = document.querySelector(".stock-details-nav-toggle");
  const backdrop = document.querySelector(".stock-details-sidebar-backdrop");
  const sidebar = document.querySelector(".sidebar");

  if (!toggle || !backdrop || !sidebar) return;

  function setNavigationOpen(isOpen) {
    document.body.classList.toggle("stock-details-nav-open", isOpen);
    toggle.setAttribute("aria-expanded", String(isOpen));
    toggle.setAttribute(
      "aria-label",
      isOpen ? "Close inventory navigation" : "Open inventory navigation"
    );
  }

  toggle.addEventListener("click", function () {
    setNavigationOpen(toggle.getAttribute("aria-expanded") !== "true");
  });

  backdrop.addEventListener("click", function () {
    setNavigationOpen(false);
  });

  sidebar.addEventListener("click", function (event) {
    if (event.target instanceof Element && event.target.closest("a")) {
      setNavigationOpen(false);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") setNavigationOpen(false);
  });

  window.addEventListener("resize", function () {
    if (window.matchMedia("(min-width: 1001px)").matches) {
      setNavigationOpen(false);
    }
  });
})();
