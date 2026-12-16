/* Desktop workspace navigation. Regular links remain the no-JavaScript fallback. */
(() => {
  "use strict";
  if (document.documentElement.dataset.layout !== "desktop"
    || !document.querySelector("[data-race-workspace]")) return;

  const NAV_LINKS = ".ra-browser a[href], [data-analysis-tab], [data-analysis-action], .ra-history-filter a[href]";
  const MOTION_CONTROLS = ".ra-rounds a, [data-analysis-tab], .schedule-date-arrow[href], [data-calendar-open]";
  const TABS = new Set(["forecast", "field", "records", "overview", "pace", "memo"]);
  const KEYS = new Set(["date", "meet", "race_id", "tab", "layout", "history_limit", "start", "end", "distance", "grade", "horse", "jockey_id", "q", "entry", "sort_prob", "add_compare"]);
  const MAX_HTML_BYTES = 4 * 1024 * 1024;
  const CACHE_TTL = 10000;
  const cache = new Map();
  const scrollPositions = new Map();
  let cacheBytes = 0;
  let displayedUrl = new URL(location.href);
  document.addEventListener("analysis:url-change", () => {
    displayedUrl = new URL(location.href);
  });
  let controller = null;
  let sequence = 0;
  let pendingControl = null;
  const root = () => document.querySelector("[data-race-workspace]");
  root().dataset.partialNavigation = "true";
  history.scrollRestoration = "manual";

  const status = document.createElement("div");
  status.className = "ra-navigation-status";
  status.hidden = true;
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  document.body.append(status);

  function targetUrl(value) {
    try {
      const url = new URL(value, location.href);
      if (url.origin !== location.origin || url.pathname !== "/analysis"
        || url.username || url.password || url.href.length > 4096) return null;
      if ([...url.searchParams.keys()].some((key) => !KEYS.has(key)
        || (key !== "horse" && url.searchParams.getAll(key).length !== 1))) return null;
      if (url.searchParams.get("layout") === "mobile") return null;
      url.searchParams.set("layout", "desktop");
      const hashTab = /^#runner-\d+/.test(url.hash) ? "records" : ({
        "#forecast-panel": "forecast", "#field-overview": "field", "#runner-records": "records",
        "#pace-workbench": "pace", "#race-memo": "memo",
      })[url.hash];
      const tab = hashTab || url.searchParams.get("tab") || "forecast";
      url.searchParams.set("tab", TABS.has(tab) ? tab : "forecast");
      url.searchParams.sort();
      return url;
    } catch (_) { return null; }
  }

  const pageKey = (url) => url.pathname + url.search + url.hash;
  const cacheKey = (url) => url.pathname + url.search;
  function forget(key) {
    const item = cache.get(key);
    if (item) cacheBytes -= item.bytes;
    cache.delete(key);
  }
  function remember(key, html, expires) {
    if (expires <= performance.now()) return;
    const bytes = new TextEncoder().encode(html).byteLength;
    if (bytes > MAX_HTML_BYTES) return;
    forget(key);
    while (cache.size && (cache.size >= 6 || cacheBytes + bytes > MAX_HTML_BYTES)) {
      forget(cache.keys().next().value);
    }
    cache.set(key, { html, bytes, expires });
    cacheBytes += bytes;
  }
  function saveScroll() {
    const url = targetUrl(displayedUrl.href);
    if (!url) return;
    const panels = [...root().querySelectorAll(".ra-rounds, .ra-field-list, .ra-horse-rail, .ra-table-scroll, .table-scroll")];
    scrollPositions.set(pageKey(url), {
      x: window.scrollX, y: window.scrollY,
      panels: panels.map((panel) => ({ x: panel.scrollLeft, y: panel.scrollTop })),
    });
    while (scrollPositions.size > 24) scrollPositions.delete(scrollPositions.keys().next().value);
  }

  function jelly(control) {
    if (!control || control.matches(".ra-meets a")
      || matchMedia("(prefers-reduced-motion: reduce)").matches || !control.animate) return;
    try {
      (control.getAnimations?.() || []).forEach((animation) => animation.cancel());
      control.animate([
        { transform: "scale(1, 1)", offset: 0 },
        { transform: "scale(1.045, .92)", offset: .24 },
        { transform: "scale(.98, 1.045)", offset: .53 },
        { transform: "scale(1.01, .985)", offset: .77 },
        { transform: "scale(1, 1)", offset: 1 },
      ], { duration: 330, easing: "ease-out" });
    } catch (_) { /* Decorative motion must never interrupt navigation. */ }
  }

  const venueAnimation = window.MapilogVenueSlider?.();
  const moveVenue = (button, animated = true) => venueAnimation?.move(button, animated);
  const syncVenueSlider = (workspace, animated = false) =>
    venueAnimation?.sync(workspace?.querySelector(".ra-meets"), animated);

  function preserveVenueBar(previous, incoming) {
    const existing = previous.querySelector(".ra-meets");
    const replacement = incoming.querySelector(".ra-meets");
    if (!existing || !replacement) return;
    const links = [...existing.querySelectorAll("a[data-meet]")];
    const nextLinks = [...replacement.querySelectorAll("a[data-meet]")];
    if (links.map((link) => link.dataset.meet).join(",") !== nextLinks.map((link) => link.dataset.meet).join(",")) return;
    links.forEach((link, index) => {
      link.href = nextLinks[index].href;
      if (nextLinks[index].hasAttribute("aria-current")) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    replacement.replaceWith(existing);
  }

  function sanitize(workspace) {
    workspace.querySelectorAll("iframe, object, embed, base, link, meta, style").forEach((node) => node.remove());
    workspace.querySelectorAll("script").forEach((node) => {
      if (node.type !== "application/json" || node.hasAttribute("src")) node.remove();
    });
    [workspace, ...workspace.querySelectorAll("*")].forEach((element) => {
      [...element.attributes].forEach(({ name, value }) => {
        if (/^on/i.test(name) || name.toLowerCase() === "srcdoc") element.removeAttribute(name);
        if (["href", "src", "xlink:href", "action", "formaction"].includes(name.toLowerCase())) {
          try {
            if (!["http:", "https:"].includes(new URL(value, location.href).protocol)) element.removeAttribute(name);
          } catch (_) { element.removeAttribute(name); }
        }
      });
    });
  }

  function parseWorkspace(html, target) {
    const parsed = new DOMParser().parseFromString(html, "text/html");
    const workspace = parsed.querySelector("[data-race-workspace]");
    if (!workspace || parsed.querySelectorAll("[data-race-workspace]").length !== 1
      || !workspace.querySelector(".ra-browser")
      || workspace.dataset.analysisTabCurrent !== target.searchParams.get("tab")) {
      throw new Error("Unexpected workspace response");
    }
    const selectedDate = workspace.querySelector('[data-calendar-value]')?.value;
    if (target.searchParams.has("date") && selectedDate !== target.searchParams.get("date")) {
      throw new Error("Unexpected race date");
    }
    const raceId = target.searchParams.get("race_id");
    if (raceId && workspace.dataset.raceId !== raceId) throw new Error("Unexpected race selection");
    if (workspace.dataset.raceId) {
      const payload = JSON.parse(workspace.querySelector("#race-study-data")?.textContent || "null");
      if (!payload?.race || String(payload.race.id) !== workspace.dataset.raceId || !Array.isArray(payload.runners)) {
        throw new Error("Missing workspace data");
      }
    }
    sanitize(workspace);
    return document.importNode(workspace, true);
  }

  async function readHtml(response, signal) {
    const reader = response.body?.getReader();
    if (!reader) throw new Error("Workspace response cannot be read");
    const decoder = new TextDecoder();
    let bytes = 0;
    let html = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (signal.aborted || bytes > MAX_HTML_BYTES) {
          await reader.cancel();
          throw new Error("Workspace response limit");
        }
        html += decoder.decode(value, { stream: true });
      }
      return html + decoder.decode();
    } finally { reader.releaseLock(); }
  }

  function setBusy(busy) {
    root()?.toggleAttribute("data-navigation-loading", busy);
    if (busy) root()?.setAttribute("aria-busy", "true");
    else root()?.removeAttribute("aria-busy");
    if (!busy) {
      pendingControl?.removeAttribute("data-navigation-pending");
      pendingControl = null;
    }
  }

  async function navigate(value, { mode = "push", control = null } = {}) {
    const target = targetUrl(value);
    if (!target || !root()) return false;
    const requestId = ++sequence;
    controller?.abort();
    setBusy(false);
    status.hidden = true;
    const venueTarget = target.searchParams.get("meet");
    const venueLink = [...(root().querySelectorAll('.ra-meets a[data-meet]'))].find((link) => link.dataset.meet === venueTarget);
    if (venueLink) moveVenue(venueLink);
    const currentTarget = targetUrl(displayedUrl.href);
    if (currentTarget && pageKey(target) === pageKey(currentTarget) && mode !== "pop") return true;
    saveScroll();
    const fallbackScroll = { x: window.scrollX, y: window.scrollY, panels: [] };
    const currentDate = root().querySelector('[data-calendar-value]')?.value;
    const currentMeet = root().querySelector('.ra-meets [aria-current="page"]')?.dataset.meet;
    const roundScroll = root().querySelector('.ra-rounds')?.scrollLeft || 0;
    const activeControl = control || document.activeElement;
    const restoreFocus = activeControl?.matches?.(NAV_LINKS) ? {
      tab: activeControl.dataset.analysisTab || (activeControl.hasAttribute("data-analysis-action") ? target.searchParams.get("tab") : null),
      meet: activeControl.dataset.meet,
      round: activeControl.closest(".ra-rounds") ? new URL(activeControl.href).searchParams.get("race_id") : null,
      date: activeControl.getAttribute("aria-label"),
    } : null;
    const aborter = new AbortController();
    controller = aborter;
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; aborter.abort(); }, 20000);
    const loading = setTimeout(() => {
      if (requestId !== sequence) return;
      status.replaceChildren(document.createTextNode("선택한 화면을 불러오는 중입니다…"));
      status.hidden = false;
    }, 180);
    pendingControl = control;
    control?.setAttribute("data-navigation-pending", "true");
    setBusy(true);
    let retrySeconds = 0;
    try {
      const key = cacheKey(target);
      let item = cache.get(key);
      if (item && item.expires <= performance.now()) { forget(key); item = null; }
      let html = item?.html;
      let expires = 0;
      if (!html) {
        const started = performance.now();
        const response = await fetch(target.pathname + target.search, {
          credentials: "same-origin",
          redirect: "error",
          headers: { Accept: "text/html", "X-Analysis-Fragment": "workspace" },
          signal: aborter.signal,
        });
        if (response.status === 429) {
          retrySeconds = Math.min(60, Number(response.headers.get("Retry-After")) || 2);
        }
        const responseUrl = targetUrl(response.url || target.href);
        if (!response.ok || !responseUrl || cacheKey(responseUrl) !== key
          || response.headers.get("X-Analysis-Fragment") !== "workspace"
          || !response.headers.get("Content-Type")?.includes("text/html")) {
          throw new Error("Workspace request failed");
        }
        const policy = response.headers.get("Cache-Control") || "";
        const maxAge = policy.match(/\bmax-age=(\d+)/i);
        if (maxAge && !/\bno-store\b/i.test(policy)) {
          const sent = Date.parse(response.headers.get("Date") || "");
          const age = Number.isFinite(sent) ? Math.max(0, Date.now() - sent) : 0;
          expires = started + Math.min(CACHE_TTL, Number(maxAge[1]) * 1000 - age);
        }
        html = await readHtml(response, aborter.signal);
      }
      const incoming = parseWorkspace(html, target);
      if (aborter.signal.aborted || requestId !== sequence) return true;
      if (!item) remember(key, html, expires);
      const previous = root();
      previous.dispatchEvent(new CustomEvent("analysis:unmount"));
      preserveVenueBar(previous, incoming);
      incoming.dataset.partialNavigation = "true";
      incoming.dataset.navigationSequence = String(requestId);
      previous.replaceWith(incoming);
      syncVenueSlider(incoming, true);
      if (mode === "push" && target.href !== location.href) history.pushState(null, "", target);
      displayedUrl = new URL(target.href);
      document.dispatchEvent(new CustomEvent("analysis:mount"));
      const position = scrollPositions.get(pageKey(target)) || fallbackScroll;
      requestAnimationFrame(() => {
        if (requestId !== sequence) return;
        const panels = incoming.querySelectorAll(".ra-rounds, .ra-field-list, .ra-horse-rail, .ra-table-scroll, .table-scroll");
        position.panels.forEach((saved, index) => panels[index]?.scrollTo(saved.x, saved.y));
        if (!position.panels.length && incoming.querySelector('[data-calendar-value]')?.value === currentDate
          && incoming.querySelector('.ra-meets [aria-current="page"]')?.dataset.meet === currentMeet) {
          incoming.querySelector('.ra-rounds')?.scrollTo(roundScroll, 0);
        }
        window.scrollTo({ left: position.x, top: position.y, behavior: "instant" });
        const runnerHash = target.hash.match(/^#runner-(\d+)(?:-(history|trials|training|jockey))?$/);
        if (runnerHash && mode !== "pop") incoming.querySelector('#runner-' + runnerHash[1])?.scrollIntoView({ block: "start", behavior: "instant" });
        if (restoreFocus && mode !== "pop") {
          const focus = [...incoming.querySelectorAll(NAV_LINKS)].find((link) =>
            restoreFocus.tab ? link.dataset.analysisTab === restoreFocus.tab
              : restoreFocus.meet ? link.dataset.meet === restoreFocus.meet
                : restoreFocus.round ? link.closest(".ra-rounds") && new URL(link.href).searchParams.get("race_id") === restoreFocus.round
                  : restoreFocus.date && link.getAttribute("aria-label") === restoreFocus.date);
          focus?.focus({ preventScroll: true });
          if (activeControl.hasAttribute("data-analysis-action")) {
            incoming.querySelector(".ra-section-nav")?.scrollIntoView({ block: "start" });
          }
          jelly(focus);
        }
      });
      status.hidden = true;
    } catch (error) {
      if (requestId !== sequence || (aborter.signal.aborted && !timedOut)) return true;
      syncVenueSlider(root(), true);
      if (mode === "pop") history.replaceState(null, "", displayedUrl);
      status.replaceChildren(document.createTextNode(retrySeconds > 0
        ? `조회가 많습니다. ${retrySeconds}초 후 다시 시도해 주세요. `
        : "화면을 불러오지 못했습니다. "));
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = "다시 시도";
      retry.addEventListener("click", () => navigate(target.href));
      const fallback = document.createElement("a");
      fallback.href = target.href;
      fallback.textContent = "페이지 열기";
      status.append(retry, document.createTextNode(" · "), fallback);
      status.hidden = false;
    } finally {
      clearTimeout(timeout);
      clearTimeout(loading);
      if (requestId === sequence) { controller = null; setBusy(false); }
    }
    return true;
  }

  syncVenueSlider(root());
  document.addEventListener("pointerdown", (event) => {
    const control = event.target.closest?.(MOTION_CONTROLS);
    if (control?.closest("[data-race-workspace]") && event.button === 0) jelly(control);
  });
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.(NAV_LINKS);
    if (!link?.closest("[data-race-workspace]") || event.defaultPrevented
      || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
      || link.hasAttribute("download") || (link.target && link.target !== "_self") || !targetUrl(link.href)) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.detail === 0) jelly(link);
    navigate(link.href, { control: link });
  }, true);
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches?.('.ra-date-form, .ra-history-filter form') || !form.closest("[data-race-workspace]")) return;
    const target = new URL(form.action, location.href);
    target.search = new URLSearchParams(new FormData(form)).toString();
    if (!targetUrl(target.href)) return;
    event.preventDefault();
    navigate(target.href);
  });
  document.addEventListener("analysis:navigate", (event) => {
    if (!targetUrl(event.detail?.href)) return;
    event.preventDefault();
    navigate(event.detail.href, { mode: event.detail.push === false ? "pop" : "push" });
  });
  window.addEventListener("popstate", () => navigate(location.href, { mode: "pop" }));
  window.addEventListener("hashchange", () => navigate(location.href, { mode: "pop" }));
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { cache.clear(); cacheBytes = 0; }
  });
})();
