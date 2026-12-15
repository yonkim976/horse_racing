(() => {
  let dashboard = document.querySelector("[data-home-dashboard]");
  if (!dashboard) return;

  // Keep ordinary HTTPS links for iOS Universal Links and desktop tabs.
  // Android Chrome can hand a direct tap to YouTube with a web fallback.
  if (/Android/.test(navigator.userAgent) && /Chrome\//.test(navigator.userAgent) &&
      !/; wv\)|SamsungBrowser|EdgA|OPR\//.test(navigator.userAgent)) {
    document.addEventListener("click", (event) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
          event.shiftKey || event.altKey) return;
      const link = event.target.closest("a[href]");
      if (!link || !dashboard.contains(link)) return;
      const match = /^https:\/\/(www\.youtube\.com\/channel\/UC[\w-]{22}|youtu\.be\/[\w-]{11}(?:\?t=\d+)?)$/.exec(link.href);
      if (!match) return;
      const fallback = encodeURIComponent(link.href);
      event.preventDefault();
      location.assign("intent://" + match[1] + "#Intent;scheme=https;" +
        "package=com.google.android.youtube;S.browser_fallback_url=" + fallback + ";end");
    });
  }

  // Keep previously shared home lesson fragments usable after the guide moved.
  function openLinkedLesson() {
    if (!/^#lesson-\d+$/.test(location.hash)) return;
    const lesson = document.getElementById(location.hash.slice(1));
    if (lesson?.matches(".mag-guides details")) lesson.open = true;
  }
  window.addEventListener("hashchange", openLinkedLesson);
  openLinkedLesson();

  let timer;

  function selectPreview(link) {
    const id = link.getAttribute("aria-controls");
    dashboard.querySelectorAll("[data-preview]").forEach((item) => {
      item.setAttribute("aria-current", String(item === link));
    });
    dashboard.querySelectorAll(".mag-previews .mag-lead").forEach((panel) => {
      panel.hidden = panel.id !== id;
    });
  }

  // The links still open the corresponding analysis if JS is unavailable.
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-preview]");
    if (!link || !dashboard.contains(link) || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectPreview(link);
  });

  function nextUpdate() {
    // A preview for a later date becomes today's lead at midnight in Korea.
    const midnight = Date.parse(dashboard.dataset.day + "T00:00:00+09:00") + 86_400_000;
    return Math.min(midnight, Number(dashboard.dataset.nextChange ?? Infinity));
  }

  function scheduleUpdate() {
    clearTimeout(timer);
    const nextChange = nextUpdate();
    if (!Number.isFinite(nextChange) || document.hidden) return;
    const delay = Math.min(Math.max(nextChange - Date.now() + 250, 0), 2_147_000_000);
    // A race card can arrive on either side of the estimated release time.
    const checkCards = dashboard.querySelector("home-carousel") && delay > 300_000;
    timer = setTimeout(update, checkCards ? 300_000 : delay, Boolean(checkCards));
  }

  function canRefresh(focused) {
    return !dashboard.contains(focused) ||
      focused.matches("[data-preview], .mag-rotation button");
  }

  function hasChanged(next) {
    return next.dataset.nextChange !== dashboard.dataset.nextChange ||
      next.dataset.day !== dashboard.dataset.day ||
      ["home-carousel", ".mag-winners", ".mag-rail"].some((selector) => {
        const before = dashboard.querySelector(selector);
        const after = next.querySelector(selector);
        // Ignore the changing slide count and pause button.
        return selector === "home-carousel"
          ? Boolean(before) !== Boolean(after)
          : before?.textContent !== after?.textContent;
      });
  }

  async function update(checkCards = false) {
    if (document.hidden) return;
    if (!checkCards && Date.now() < nextUpdate()) {
      scheduleUpdate();
      return;
    }
    // Keep keyboard focus in place while someone is using a home card.
    if (!canRefresh(document.activeElement)) {
      timer = setTimeout(update, 5_000, checkCards);
      return;
    }
    try {
      const response = await fetch(location.href, { cache: "no-cache" });
      if (response.ok) {
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        const next = page.querySelector("[data-home-dashboard]");
        const focused = document.activeElement;
        if (next && hasChanged(next) && canRefresh(focused)) {
          const restoreFocus = dashboard.contains(focused);
          const carousel = dashboard.querySelector("home-carousel");
          const nextCarousel = next.querySelector("home-carousel");
          if (carousel && nextCarousel && dashboard.dataset.day === next.dataset.day) {
            nextCarousel.replaceWith(carousel);
          }
          const more = next.querySelector(".home-race-more");
          if (more && dashboard.querySelector(".home-race-more[open]")) more.open = true;
          const selected = dashboard.querySelector('[data-preview][aria-current="true"]');
          const retained = Array.from(next.querySelectorAll("[data-preview]"))
            .find((link) => link.href === selected?.href);
          const lessons = next.querySelectorAll(".mag-guides details");
          dashboard.querySelectorAll(".mag-guides details").forEach((lesson, i) => {
            if (lessons[i]) lessons[i].open = lesson.open;
          });
          dashboard.replaceWith(next);
          dashboard = next;
          if (retained) selectPreview(retained);
          if (restoreFocus) {
            const target = Array.from(dashboard.querySelectorAll("[data-preview]"))
              .find((link) => link.href === focused.href);
            const control = focused.isConnected ? focused : target || dashboard.querySelector(".mag-rail a");
            control.focus({ preventScroll: true });
          }
          scheduleUpdate();
          return;
        }
      }
    } catch {
      // Keep the visible schedule and retry after the live response cache expires.
    }
    if (checkCards) return scheduleUpdate();
    clearTimeout(timer);
    timer = setTimeout(update, 20_000);
  }

  document.addEventListener("visibilitychange", scheduleUpdate);
  window.addEventListener("pageshow", scheduleUpdate);
  scheduleUpdate();
})();
