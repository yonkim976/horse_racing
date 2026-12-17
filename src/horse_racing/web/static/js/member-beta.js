(() => {
  "use strict";

  const article = document.querySelector("[data-beta-article]");
  if (!article) return;

  const panel = article.querySelector("[data-member-endpoint]");
  const body = panel.querySelector("[data-member-body]");
  const fallback = panel.querySelector("[data-member-fallback]");
  const status = panel.querySelector("[data-member-status]");
  const memberHeading = panel.querySelector("h2");
  const tocLinks = article.querySelectorAll(".race-article-toc a");
  const articleSlug = article.dataset.betaArticle;
  let activeRequest;
  let reportedView = false;

  function track(event, source) {
    window.dispatchEvent(new CustomEvent("mapilog:beta-analytics", {
      detail: { event, article_slug: articleSlug, source }
    }));
  }

  function referralSource() {
    const explicit = new URLSearchParams(location.search).get("utm_source")?.toLowerCase();
    if (explicit === "youtube") return "youtube";
    if (["geombit", "gumvit", "검빛"].includes(explicit)) return "geombit";
    if (!document.referrer) return undefined;
    const host = new URL(document.referrer).hostname;
    if (host === "youtu.be" || host === "youtube.com" || host.endsWith(".youtube.com")) return "youtube";
    if (host === "gumvit.com" || host.endsWith(".gumvit.com")) return "geombit";
    return undefined;
  }

  const source = referralSource();
  if (source) track("mapilog_referral_landing", source);

  async function loadMember({ retry = false } = {}) {
    activeRequest?.abort();
    const request = new AbortController();
    activeRequest = request;
    body.replaceChildren();
    fallback.hidden = true;
    status.classList.remove("beta-sr-only");
    status.textContent = "심층 해설을 불러오는 중…";
    body.setAttribute("aria-busy", "true");

    try {
      const response = await fetch(panel.dataset.memberEndpoint, {
        cache: "no-store",
        credentials: "same-origin",
        redirect: "error",
        signal: request.signal
      });
      if (![200, 401, 403, 503].includes(response.status) ||
          !response.headers.get("content-type")?.startsWith("text/html")) {
        throw new Error("Unexpected member response");
      }

      const markup = new DOMParser().parseFromString(await response.text(), "text/html");
      const fragment = markup.body.firstElementChild;
      if (!fragment?.hasAttribute("data-member-state")) throw new Error("Missing member content");
      if (request.signal.aborted) return;

      body.append(fragment);
      status.classList.add("beta-sr-only");
      status.textContent = retry ? {
        member: "심층 해설을 불러왔습니다.",
        guest: "심층 해설 로그인 안내를 불러왔습니다.",
        pending: "상세 해설 준비 중입니다."
      }[fragment.dataset.memberState] || "" : "";
      if (fragment.hasAttribute("data-member-sign-up")) track("mapilog_member_sign_up");
      if (fragment.dataset.memberState === "member" && !reportedView && "IntersectionObserver" in window) {
        const observer = new IntersectionObserver((entries) => {
          if (!entries.some(entry => entry.isIntersecting)) return;
          observer.disconnect();
          if (request.signal.aborted || reportedView) return;
          reportedView = true;
          track("mapilog_member_analysis_view");
        });
        observer.observe(fragment.firstElementChild || fragment);
        request.signal.addEventListener("abort", () => observer.disconnect(), { once: true });
      }
    } catch {
      if (request.signal.aborted) return;
      status.textContent = "지금은 심층 해설을 열 수 없습니다.";
      const retryLink = fallback.querySelector("a");
      retryLink.textContent = "다시 확인";
      retryLink.removeAttribute("data-beta-event");
      fallback.hidden = false;
    } finally {
      if (!request.signal.aborted) {
        panel.style.removeProperty("min-block-size");
        body.removeAttribute("aria-busy");
      }
    }
  }

  article.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link) return;
    if (link.dataset.betaEvent) track(link.dataset.betaEvent);
    if (link.hasAttribute("data-member-retry") && !event.metaKey && !event.ctrlKey &&
        !event.shiftKey && !event.altKey && !event.defaultPrevented && event.button === 0) {
      event.preventDefault();
      memberHeading.focus({ preventScroll: true });
      loadMember({ retry: true });
    }
  });

  // A different tab may revoke the session while this document is hidden.
  function clearMember() {
    if (body.firstElementChild?.dataset.memberState === "member") {
      panel.style.minBlockSize = `${panel.getBoundingClientRect().height}px`;
    }
    activeRequest?.abort();
    body.replaceChildren();
  }
  window.addEventListener("mapilog:member-session-ended", () => {
    clearMember();
    if (!document.hidden) loadMember({ retry: true });
  });
  window.addEventListener("pagehide", clearMember);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) clearMember();
    else if (!activeRequest || activeRequest.signal.aborted) loadMember();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && !document.hidden && activeRequest?.signal.aborted) loadMember();
    // The initial fragment jump can clear focus set by a deferred script.
    if (!event.persisted && location.hash === "#member-analysis") {
      requestAnimationFrame(() => {
        if (location.hash === "#member-analysis" && document.activeElement === document.body) {
          memberHeading.focus({ preventScroll: true });
        }
      });
    }
  });
  function syncContents() {
    const sectionHash = location.hash.startsWith("#pace-") ? "#pace" : location.hash;
    tocLinks.forEach(link => {
      if (link.hash === sectionHash) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  window.addEventListener("hashchange", () => {
    syncContents();
    if (location.hash === "#member-analysis") memberHeading.focus({ preventScroll: true });
  });
  syncContents();
  if (!document.hidden) loadMember();

  const pace = article.querySelector("[data-beta-pace]");
  if (!pace) return;

  const controls = pace.querySelector("[data-beta-stage-controls]");
  const buttons = [...controls.querySelectorAll("[data-beta-stage-target]")];
  const stages = [...pace.querySelectorAll("[data-beta-stage]")];
  const markers = [...pace.querySelectorAll("[data-beta-marker]")];

  function selectStage(point) {
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.betaStageTarget === point)));
    stages.forEach(stage => { stage.hidden = stage.dataset.betaStage !== point; });
    markers.forEach(marker => marker.classList.toggle("is-selected", marker.dataset.betaMarker === point));
  }

  function stageFromHash() {
    return stages.find(stage => `#${stage.id}` === location.hash);
  }

  if (buttons.length > 1) {
    controls.hidden = false;
    stages[0].parentElement.classList.add("is-interactive");
    selectStage(stageFromHash()?.dataset.betaStage || stages[0].dataset.betaStage);
    controls.addEventListener("click", event => {
      const button = event.target.closest("[data-beta-stage-target]");
      if (!button) return;
      selectStage(button.dataset.betaStageTarget);
      const hash = `#${button.getAttribute("aria-controls")}`;
      if (location.hash !== hash) {
        history.replaceState(history.state, "", hash);
        syncContents();
      }
    });
    window.addEventListener("hashchange", () => {
      const stage = stageFromHash();
      if (!stage?.hidden) return;
      selectStage(stage.dataset.betaStage);
      stage.scrollIntoView({ block: "start" });
    });
  }
})();
