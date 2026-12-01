(() => {
  function openHorse(hash) {
    const details = document.getElementById(hash.slice(1));
    if (details instanceof HTMLDetailsElement && details.closest(".race-article-runners")) {
      details.open = true;
      return details;
    }
  }

  openHorse(window.location.hash);
  window.addEventListener("hashchange", () => openHorse(window.location.hash));

  for (const link of document.querySelectorAll("[data-article-horse-link]")) {
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      openHorse(link.hash)?.querySelector("summary")?.focus({ preventScroll: true });
    });
  }
})();
