(() => {
  let dashboard = document.querySelector("[data-home-dashboard]");
  if (!dashboard) return;

  let timer;

  function scheduleUpdate() {
    clearTimeout(timer);
    const nextChange = Number(dashboard.dataset.nextChange);
    if (!Number.isFinite(nextChange) || document.hidden) return;
    const delay = Math.min(Math.max(nextChange - Date.now() + 250, 0), 2_147_000_000);
    timer = setTimeout(update, delay);
  }

  async function update() {
    if (document.hidden) return;
    if (Date.now() < Number(dashboard.dataset.nextChange)) {
      scheduleUpdate();
      return;
    }
    // Keep keyboard focus in place while someone is using a home card.
    if (dashboard.contains(document.activeElement)) {
      timer = setTimeout(update, 5_000);
      return;
    }
    try {
      const response = await fetch(location.href, { cache: "no-cache" });
      if (response.ok) {
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        const next = page.querySelector("[data-home-dashboard]");
        if (next && next.dataset.nextChange !== dashboard.dataset.nextChange
            && !dashboard.contains(document.activeElement)) {
          const more = next.querySelector(".home-race-more");
          if (more && dashboard.querySelector(".home-race-more[open]")) more.open = true;
          dashboard.replaceWith(next);
          dashboard = next;
          scheduleUpdate();
          return;
        }
      }
    } catch {
      // Keep the visible schedule and retry after the live response cache expires.
    }
    clearTimeout(timer);
    timer = setTimeout(update, 20_000);
  }

  document.addEventListener("visibilitychange", scheduleUpdate);
  window.addEventListener("pageshow", scheduleUpdate);
  scheduleUpdate();
})();
