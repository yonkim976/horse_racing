(() => {
  const root = document.querySelector("[data-race-detail-workspace]");
  if (!root) return;
  const nav = root.querySelector(".race-detail-tabs");
  const links = new Map([...nav.querySelectorAll("[data-race-detail-tab]")]
    .map(link => [link.dataset.raceDetailTab, link]));
  const panes = new Map([...root.querySelectorAll("[data-race-detail-pane]")]
    .map(pane => [pane.dataset.raceDetailPane, pane]));
  const normalize = key => {
    if (key === "training" || key === "medical") return "care";
    return key;
  };
  let active = null;
  const activate = key => {
    if (!links.has(key)) key = "result";
    if (active !== key) {
      active = key;
      panes.forEach((pane, name) => { pane.hidden = name !== key; });
      links.forEach((link, name) => {
        if (name === key) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
      root.dispatchEvent(new CustomEvent("race-detail-pane-shown", { detail:key }));
    }
    return key;
  };
  const resolve = url => {
    let target = null;
    try { target = document.getElementById(decodeURIComponent(url.hash.slice(1))); } catch { /* Invalid fragment. */ }
    const pane = target?.closest("[data-race-detail-pane]");
    const key = pane && root.contains(pane) ? pane.dataset.raceDetailPane : null;
    return { target: key && links.has(key) ? target : null, key: key || normalize(url.searchParams.get("tab")) };
  };
  const revealTab = key => {
    const link = links.get(key);
    const navRect = nav.getBoundingClientRect();
    const linkRect = link.getBoundingClientRect();
    if (linkRect.left < navRect.left) nav.scrollLeft -= navRect.left - linkRect.left + 5;
    else if (linkRect.right > navRect.right) nav.scrollLeft += linkRect.right - navRect.right + 5;
  };
  const restore = () => {
    const url = new URL(window.location.href);
    const {target, key} = resolve(url);
    const selected = activate(key);
    if ((target || url.searchParams.has("tab")) && url.searchParams.get("tab") !== selected) {
      url.searchParams.set("tab", selected);
      history.replaceState(history.state, "", url);
    }
    revealTab(selected);
    const savedScroll = history.state?.raceDetailScrollY;
    if (Number.isFinite(savedScroll)) {
      requestAnimationFrame(() => window.scrollTo({ top:savedScroll, behavior:"instant" }));
    } else if (target) {
      requestAnimationFrame(() => {
        if (!target.closest("[hidden]")) target.scrollIntoView({ behavior:"instant", block:"start" });
      });
    }
  };
  root.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("download")) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname) return;
    const {target, key} = resolve(url);
    if (!link.hasAttribute("data-race-detail-tab") && !target) return;
    event.preventDefault();
    const offset = Number.parseFloat(getComputedStyle(nav).top) || 0;
    const pastTabs = root.getBoundingClientRect().top < offset;
    const selected = links.has(key) ? key : "result";
    url.searchParams.set("tab", selected);
    if (url.href !== location.href) {
      history.replaceState({ ...history.state, raceDetailScrollY:window.scrollY }, "");
      history.pushState(null, "", url);
    }
    activate(selected);
    revealTab(selected);
    if (target) {
      target.setAttribute("tabindex", "-1");
      target.focus({ preventScroll:true });
      target.scrollIntoView({ behavior:"instant", block:"start" });
    } else if (pastTabs) {
      root.scrollIntoView({ behavior:"instant", block:"start" });
    }
  });
  window.addEventListener("popstate", restore);
  window.addEventListener("hashchange", restore);
  const header = document.querySelector(".site-header");
  const measureOffsets = () => {
    const headerHeight = header && getComputedStyle(header).position === "sticky"
      ? Math.ceil(header.getBoundingClientRect().height) : 0;
    root.style.setProperty("--race-detail-header-offset", `${headerHeight}px`);
    root.style.setProperty("--race-detail-tabs-height", `${Math.ceil(nav.getBoundingClientRect().height)}px`);
  };
  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(measureOffsets);
    if (header) observer.observe(header);
    observer.observe(nav);
  }
  window.addEventListener("resize", measureOffsets, { passive:true });
  measureOffsets();
  restore();
})();
