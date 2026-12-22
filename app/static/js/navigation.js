(() => {
  const header = document.querySelector(".site-header");
  if (!header) return;

  const toggle = header.querySelector(".nav-toggle");
  const mobile = window.matchMedia("(max-width: 800px)");

  function setOpen(open) {
    header.classList.toggle("is-menu-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
  }

  toggle.addEventListener("click", () => {
    setOpen(toggle.getAttribute("aria-expanded") !== "true");
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
      setOpen(false);
      toggle.focus();
    }
  });
  document.addEventListener("pointerdown", (event) => {
    if (!header.contains(event.target) && toggle.getAttribute("aria-expanded") === "true") {
      setOpen(false);
    }
  });
  window.addEventListener("resize", () => {
    if (!mobile.matches) setOpen(false);
  });
  header.classList.add("has-mobile-menu");
  toggle.hidden = false;
})();
