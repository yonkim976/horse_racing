(() => {
  const menus = document.querySelectorAll("[data-racing-info]");
  if (!menus.length) return;

  const closeOutside = (event) => {
    for (const menu of menus) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    }
  };

  document.addEventListener("click", closeOutside, true);
  document.addEventListener("focusin", closeOutside);
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.key !== "Escape") return;
    const menu = document.querySelector("[data-racing-info][open]");
    if (!menu) return;
    menu.open = false;
    menu.querySelector("summary").focus({ preventScroll: true });
    event.preventDefault();
  });

  const compactLayout = window.matchMedia("(max-width: 970px)");
  compactLayout.addEventListener("change", () => {
    for (const menu of menus) menu.open = false;
  });
})();
