(() => {
  "use strict";

  const body = document.body;
  const buttons = document.querySelectorAll("[data-print-format]");
  if (!body || !buttons.length) return;

  let restoreTimer;
  const restoreScreen = () => {
    body.classList.remove("print-a4", "print-thermal");
    window.clearTimeout(restoreTimer);
  };

  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      restoreScreen();
      body.classList.add(button.dataset.printFormat === "thermal" ? "print-thermal" : "print-a4");
      window.addEventListener("afterprint", restoreScreen, { once: true });
      window.requestAnimationFrame(() => window.print());
      // Safety reset for browsers that do not dispatch afterprint.
      restoreTimer = window.setTimeout(restoreScreen, 120000);
    });
  });

  if ("onafterprint" in window) {
    window.addEventListener("afterprint", restoreScreen);
  }
  if (window.matchMedia) {
    const printMedia = window.matchMedia("print");
    const restoreAfterPrint = (event) => { if (!event.matches) restoreScreen(); };
    if (printMedia.addEventListener) printMedia.addEventListener("change", restoreAfterPrint);
    else if (printMedia.addListener) printMedia.addListener(restoreAfterPrint);
  }
})();
