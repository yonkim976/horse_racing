(() => {
  "use strict";
  const { container, measurement, suppressNotice } = document.currentScript.dataset;
  const readingPolicy = location.pathname === "/terms" ||
    (location.pathname === "/privacy" && location.hash === "#member-policy");
  const key = "mapilog-analytics-v1";
  const lifetime = 180 * 86400000;
  const notice = document.querySelector(".stats-notice");
  const dialog = document.getElementById("stats-dialog");
  const openers = document.querySelectorAll("[data-stats-open]");
  const collectionBox = dialog.querySelector('[name="analytics-collection"]');
  const transferBox = dialog.querySelector('[name="analytics-transfer"]');
  const error = dialog.querySelector(".stats-error");
  const status = document.querySelector("[data-stats-status]");
  let loaded = false;
  let expiryTimer;

  function readChoice() {
    try {
      const value = JSON.parse(localStorage.getItem(key));
      if (!value) return null;
      const age = Date.now() - value.saved;
      if (age >= 0 && age < lifetime && typeof value.saved === "number" &&
          typeof value.collection === "boolean" && typeof value.transfer === "boolean") {
        return value;
      }
    } catch { /* Storage may be unavailable. Remain opted out. */ }
    return null;
  }

  function clearCookies() {
    for (const item of document.cookie.split(";")) {
      const name = item.split("=")[0].trim();
      if (!/^(_ga(_[a-zA-Z0-9_-]+)?|_gid|_gat(_[a-zA-Z0-9_-]+)?)$/.test(name)) continue;
      document.cookie = name + "=; Max-Age=0; Path=/";
      document.cookie = name + "=; Max-Age=0; Path=/; Domain=mapilog.xyz";
    }
  }

  function start() {
    if (loaded || !container || !measurement ||
        !["mapilog.xyz", "www.mapilog.xyz"].includes(location.hostname)) return;
    loaded = true;
    window["ga-disable-" + measurement] = false;
    const layer = window.dataLayer = window.dataLayer || [];
    function gtag() { layer.push(arguments); }
    gtag("consent", "default", {
      analytics_storage: "granted", ad_storage: "denied",
      ad_user_data: "denied", ad_personalization: "denied"
    });
    layer.push({ "gtm.start": Date.now(), event: "gtm.js" });
    const script = document.createElement("script");
    script.async = true;
    script.src = "https://www.googletagmanager.com/gtm.js?id=" + container;
    document.head.appendChild(script);
  }

  let choiceOnPage = null;

  const betaEvents = new Set([
    "mapilog_referral_landing",
    "mapilog_deep_analysis_click",
    "mapilog_member_sign_up",
    "mapilog_member_analysis_view",
    "mapilog_next_race_click"
  ]);

  window.addEventListener("mapilog:beta-analytics", ({ detail }) => {
    const choice = readChoice();
    if (!loaded || !choice?.collection || !choice.transfer || !detail) return;
    const { event, article_slug, source } = detail;
    if (!betaEvents.has(event) || typeof article_slug !== "string" ||
        !/^\d{4}-\d{2}-\d{2}-busan-(?:[1-9]|10)r$/.test(article_slug)) return;
    const entry = { event, article_slug };
    if (event === "mapilog_referral_landing") {
      if (source !== "youtube" && source !== "geombit") return;
      entry.source = source;
    }
    window.dataLayer.push(entry);
  });

  function updateNotice() {
    notice.hidden = readingPolicy || suppressNotice !== undefined || !!choiceOnPage || dialog.open;
  }

  function apply(choice) {
    choiceOnPage = choice;
    const allowed = choice?.collection && choice?.transfer;
    clearTimeout(expiryTimer);
    if (choice) {
      // Recheck long-lived tabs without overflowing the browser's timer limit.
      expiryTimer = setTimeout(sync, Math.min(86400000, choice.saved + lifetime - Date.now()));
    }
    updateNotice();
    if (status) {
      if (!choice) status.textContent = "선택 전 · 수집 안 함";
      else if (allowed) status.textContent = "방문 통계 허용";
      else if (choice.collection || choice.transfer) status.textContent = "일부 동의 · 수집 안 함";
      else status.textContent = "필수만 허용";
    }
    if (allowed) {
      start();
    } else if (container) {
      window["ga-disable-" + measurement] = true;
      try { clearCookies(); } catch { /* Cookie access may be blocked. */ }
      // Unload the container and its event listeners after withdrawal.
      if (loaded) location.reload();
    }
  }

  function sync() {
    apply(readChoice());
  }

  function save(collection, transfer) {
    const next = { collection, transfer, saved: Date.now() };
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      if (collection && transfer) {
        if (!dialog.open) openSettings();
        error.textContent = "선택을 저장할 수 없습니다. 브라우저의 사이트 데이터 설정을 확인해 주세요.";
        error.hidden = false;
        return;
      }
      try { localStorage.removeItem(key); } catch { /* Stay disabled on this page. */ }
    }
    if (dialog.open) dialog.close();
    apply(next);
  }

  function openSettings() {
    collectionBox.checked = !!choiceOnPage?.collection;
    transferBox.checked = !!choiceOnPage?.transfer;
    error.hidden = notice.hidden = true;
    dialog.showModal();
    dialog.scrollTop = 0;
  }

  for (const opener of openers) {
    opener.hidden = false;
    opener.addEventListener("click", openSettings);
  }
  dialog.addEventListener("change", () => { error.hidden = true; });
  dialog.addEventListener("close", updateNotice);
  dialog.querySelector("[data-stats-close]").addEventListener("click", () => dialog.close());
  dialog.querySelector("[data-stats-save]").addEventListener("click", () => {
    save(collectionBox.checked, transferBox.checked);
  });
  notice.querySelector("[data-stats-allow]").addEventListener("click", () => save(true, true));
  document.querySelectorAll("[data-stats-deny]").forEach(button => {
    button.addEventListener("click", () => save(false, false));
  });
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) {
      if (dialog.open) dialog.close();
      sync();
    }
  });
  window.addEventListener("pageshow", event => { if (event.persisted) sync(); });
  sync();

  // Leave just enough room to scroll the footer above the consent notice.
  if ("ResizeObserver" in window) {
    new ResizeObserver(() => {
      if (!notice.hidden) document.body.style.setProperty("--stats-notice-height", notice.offsetHeight + "px");
    }).observe(notice);
  }
})();
