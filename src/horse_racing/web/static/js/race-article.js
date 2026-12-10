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

  const card = document.querySelector("[data-runner-card-url]");
  if (!card) return;
  const raceDay = Date.parse(`${card.dataset.raceDate}T00:00:00+09:00`);
  const nextDay = raceDay + 24 * 60 * 60 * 1000;
  const refreshMs = 30_000;
  let timer;
  let refreshing = false;

  function setLine(details, selector, text) {
    const line = details.querySelector(selector);
    if (line.textContent !== text) line.textContent = text;
    line.hidden = !text;
  }

  async function refreshCard() {
    clearTimeout(timer);
    if (document.hidden || refreshing || !Number.isFinite(raceDay)) return;
    const now = Date.now();
    if (now >= nextDay) return;
    if (now < raceDay) {
      timer = setTimeout(refreshCard, Math.min(raceDay - now, 2_147_483_647));
      return;
    }

    refreshing = true;
    try {
      const response = await fetch(card.dataset.runnerCardUrl, { cache: "no-store" });
      if (!response.ok) return;
      const data = await response.json();
      for (const details of card.querySelectorAll("details")) {
        const runner = data[details.id.slice("horse-".length)];
        if (!runner || details.querySelector("[data-runner-name]").textContent !== runner.name) {
          continue;
        }
        setLine(details, "[data-runner-profile]", runner.profile);
        setLine(details, "[data-runner-race-day]", runner.race_day.join(" · "));
        const previous = runner.previous_changes || [];
        const notices = runner.notices || [];
        setLine(details, "[data-runner-previous-changes]",
          previous.length ? `직전 대비 · ${previous.join(" · ")}` : "");
        setLine(details, "[data-runner-notices]",
          notices.length ? `당일 공지 · ${notices.join(" · ")}` : "");
      }
    } catch {
      // Keep the last rendered values when the connection drops.
    } finally {
      refreshing = false;
      if (!document.hidden) timer = setTimeout(refreshCard, refreshMs);
    }
  }

  document.addEventListener("visibilitychange", refreshCard);
  refreshCard();
})();
