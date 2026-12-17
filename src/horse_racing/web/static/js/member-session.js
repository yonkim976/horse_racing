(() => {
  "use strict";

  const eventName = "mapilog:member-session-ended";
  const returnKey = "mapilog:member-session-return";
  let channel;
  try {
    channel = new BroadcastChannel("mapilog:member-session");
  } catch {
    // Storage events also work when BroadcastChannel is unavailable.
  }

  function notifyReader() {
    window.dispatchEvent(new Event(eventName));
  }

  channel?.addEventListener("message", (event) => {
    if (event.data === "ended") notifyReader();
  });
  window.addEventListener("storage", (event) => {
    if (event.key === eventName && event.newValue === "ended") notifyReader();
  });

  function publishEnd() {
    if (channel) {
      try {
        channel.postMessage("ended");
        return;
      } catch {
        // Fall back to a storage event if the channel cannot send.
      }
    }
    try {
      localStorage.setItem(eventName, "ended");
      localStorage.removeItem(eventName);
    } catch {
      // Readers still revalidate when restored or made visible.
    }
  }

  document.addEventListener("submit", (event) => {
    if (event.defaultPrevented || !event.target.matches("form[data-member-session-end]")) return;
    try {
      sessionStorage.setItem(returnKey, String(Date.now()));
    } catch {
      // A blocked storage API must not prevent the native form submission.
    }
  });

  // The native POST only redirects here after revoking the server session.
  // The member error and reauthentication pages discard the marker as well.
  let submittedAt;
  try {
    submittedAt = sessionStorage.getItem(returnKey);
    if (submittedAt !== null) sessionStorage.removeItem(returnKey);
  } catch {
    // No marker is available to associate this page with a submission.
  }
  const elapsed = Date.now() - Number(submittedAt);
  const navigation = performance.getEntriesByType?.("navigation")[0];
  const publicReturn = location.pathname === "/articles" ||
    (/^\/articles\/[^/]+$/.test(location.pathname) && location.hash === "#member-analysis");
  if (submittedAt && elapsed >= 0 && elapsed < 300_000 && publicReturn &&
      (!navigation || navigation.redirectCount > 0)) {
    publishEnd();
  }

  // The no-script fallback link can also open the member fragment as a document.
  // Embedded fragments are handled by member-beta.js.
  let standalone = document.querySelector("body > [data-member-state='member']");
  if (!standalone) return;

  let cleared = false;
  function clearStandalone() {
    standalone?.remove();
    standalone = null;
    cleared = true;
  }

  function restoreStandalone() {
    if (!cleared || document.hidden) return;
    cleared = false;
    location.reload();
  }

  window.addEventListener(eventName, () => {
    clearStandalone();
    restoreStandalone();
  });
  window.addEventListener("pagehide", clearStandalone);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) restoreStandalone();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) clearStandalone();
    else restoreStandalone();
  });
  if (document.hidden) clearStandalone();
})();
