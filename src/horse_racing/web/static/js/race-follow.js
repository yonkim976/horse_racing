/* Time-based race following, independent of result ingestion. */
(() => {
  "use strict";
  function pickRace(races, now, grace = 60000) {
    const timed = races.filter(r => Number.isSafeInteger(r.id) && Number.isFinite(r.start)
      && r.status !== "cancelled").sort((a, b) => a.start - b.start);
    return timed.find(r => r.start + grace > now) || timed[timed.length - 1] || null;
  }

  function createFollower({ now, races, initialId, select, render = () => {} }) {
    let selected = initialId, pinned = false, generation = 0, pending = false, retryAt = 0;
    return {
      pin(value, id = selected) { pinned = value; selected = id; generation++; retryAt = 0; },
      get pinned() { return pinned; },
      async tick() {
        const current = pickRace(races(), now());
        render(current, pinned);
        if (pinned || !current || current.id === selected || pending || now() < retryAt) return;
        const version = generation;
        pending = true;
        try {
          if (await select(current.id)) {
            if (version === generation) selected = current.id;
          } else if (version === generation) retryAt = now() + 15000;
        } catch (_) {
          if (version === generation) retryAt = now() + 15000;
        } finally { pending = false; }
      },
    };
  }
  if (typeof module !== "undefined" && module.exports) module.exports = { pickRace, createFollower };
  if (typeof document === "undefined") return;
  const source = document.querySelector("[data-race-follow-data]");
  const controls = document.querySelector("[data-race-follow-controls]");
  if (!source || !controls) return;
  let data, contextUrl = new URL(location.href), clockAt = performance.now();
  let refreshing = false, pollAt = 0, disposed = false, requestController;
  let serverAt = 0;
  const valid = value => value && /^\d{4}-\d{2}-\d{2}$/.test(value.date)
    && typeof value.today === "string" && Number.isFinite(value.serverNow)
    && value.graceMs === 60000 && Array.isArray(value.races) && value.races.length <= 100
    && value.races.every(r => Number.isSafeInteger(r.id) && r.id > 0
      && (r.start === null || Number.isFinite(r.start)) && typeof r.status === "string");
  try { data = JSON.parse(source.textContent); } catch (_) { return; }
  if (!valid(data)) return;
  serverAt = data.serverNow;
  const now = () => serverAt + performance.now() - clockAt;
  const live = () => data.date === data.today && data.races.some(r => Number.isFinite(r.start));
  const mobile = document.documentElement.dataset.layout === "mobile";
  const resume = controls.querySelector("[data-race-follow-resume]");
  const status = controls.querySelector("[data-race-follow-status]");
  const manuallySelected = () => contextUrl.searchParams.has("race_id")
    || contextUrl.searchParams.has("trial_id") || /^#round-\d+$/.test(contextUrl.hash);
  const selectedId = () => mobile
    ? Number(contextUrl.hash.match(/^#round-(\d+)$/)?.[1]
      || contextUrl.searchParams.get("race_id")
      || document.querySelector(".mobile-round.is-current")?.id.replace("round-", ""))
    : Number(document.querySelector("[data-dashboard-detail]")?.dataset.raceId);
  const mobileCards = () => [...document.querySelectorAll(".mobile-round[id]")];
  const jumpLinks = () => [...document.querySelectorAll('.mobile-round-jump a[data-round-id]')];
  const roundId = link => link.dataset.roundId;

  const clockFormatter = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  const stateFor = (race, time) => {
    if (race.status === "completed") return ["completed", "종료"];
    if (race.status === "cancelled") return ["cancelled", "취소"];
    if (Number.isFinite(race.start) && time >= race.start + data.graceMs) return ["awaiting", "결과 대기"];
    return ["scheduled", "예정"];
  };

  let lastRender = "";
  function render(current, pinned) {
    const time = now();
    const signature = JSON.stringify([live(), current?.id, pinned,
      data.races.map(r => [r.id, r.start, stateFor(r, time)[0]])]);
    if (signature === lastRender) return;
    lastRender = signature;
    controls.hidden = !live();
    resume.hidden = !pinned;
    const message = pinned ? "선택한 일정 보기"
      : mobile ? "출발 1분 뒤 다음 경주 표시" : "출발 1분 후 자동 전환";
    if (status.textContent !== message) status.textContent = message;
    if (!live()) return;

    const rows = new Map(data.races.map(r => [r.id, r]));
    function updateClocks(container, race) {
      const label = Number.isFinite(race.start) ? clockFormatter.format(race.start) : "미정";
      container.querySelectorAll("[data-race-follow-clock]").forEach(node => {
        if (node.textContent !== label) node.textContent = label;
      });
      const unit = container.querySelector(".schedule-mobile-clock small");
      if (unit) unit.textContent = label === "미정" ? "출발 시각" : "출발";
    }

    if (mobile) {
      for (const card of mobileCards()) {
        const id = Number(card.id.replace("round-", ""));
        const race = rows.get(id);
        if (!race) continue;
        if (!pinned) card.classList.toggle("is-current", id === current?.id);
        updateClocks(card, race);
        const link = card.querySelector(".mobile-round-head");
        const badge = link?.querySelector("[data-race-follow-state]");
        if (!badge) continue;
        const [state, label] = stateFor(race, time);
        badge.className = {completed: "mobile-complete-tag", cancelled: "schedule-cancelled",
          awaiting: "mobile-awaiting-tag", scheduled: "mobile-live-tag"}[state];
        badge.textContent = state === "cancelled" ? "경주 취소" : label;
        const href = new URL(link.href);
        const finished = state === "completed";
        if (finished) href.searchParams.set("view", "full");
        else href.searchParams.delete("view");
        link.href = href;
        link.setAttribute("aria-label", `${link.dataset.raceLabel} 경주 ${finished ? "결과" : "분석"} 열기`);
        const action = link.querySelector(".schedule-mobile-detail");
        if (action?.firstChild) action.firstChild.textContent = finished ? "결과 " : "상세 ";
      }
      for (const link of jumpLinks()) {
        const race = rows.get(Number(roundId(link).replace("round-", "")));
        if (!race) continue;
        link.classList.toggle("is-next", race.id === current?.id);
        updateClocks(link, race);
        const badge = link.querySelector("[data-race-follow-state]");
        if (badge) {
          const [state, label] = stateFor(race, time);
          badge.className = state === "completed" ? "ma-finished-label" : state === "scheduled" ? "ma-next-label" : "";
          badge.textContent = `${label} · `;
        }
      }
    } else {
      document.querySelectorAll("[data-dashboard-race-id]").forEach(row => {
        const race = rows.get(Number(row.dataset.dashboardRaceId));
        if (!race) return;
        updateClocks(row, race);
        const badge = row.querySelector(".race-status-badge");
        if (badge) {
          const [state, label] = stateFor(race, time);
          badge.className = `race-status-badge status ${state}`;
          badge.textContent = label;
          if (race.status === "scheduled" && race.id === selectedId()) {
            const detail = document.querySelector("[data-dashboard-detail] .race-hero .status.scheduled");
            if (detail) detail.textContent = label;
          }
        }
      });
    }
  }

  function select(id) {
    if (!mobile) return new Promise(resolve => {
      document.dispatchEvent(new CustomEvent("race-follow-select", { detail: { id, done: resolve } }));
    });
    if (!document.getElementById(`round-${id}`)) return false;
    document.dispatchEvent(new CustomEvent("race-follow-mobile-selected", { detail: { id } }));
    return true;
  }
  const follower = createFollower({ now, races: () => data.races,
    initialId: selectedId(), select, render });
  follower.pin(manuallySelected(), selectedId());
  const tick = () => { if (!disposed && !document.hidden && live()) return follower.tick(); };

  async function refresh() {
    if (disposed || document.hidden || !live() || refreshing || performance.now() < pollAt) return;
    refreshing = true;
    pollAt = performance.now() + 60000;
    const version = contextUrl.href;
    requestController = new AbortController();
    const started = performance.now();
    const deadline = setTimeout(() => requestController.abort(), 8000);
    try {
      const url = new URL("/api/race-follow", location.origin);
      url.searchParams.set("date", data.date);
      if (data.meet != null) url.searchParams.set("meet", data.meet);
      const response = await fetch(url, { credentials: "same-origin", cache: "no-store",
        signal: requestController.signal });
      if (!response.ok) return;
      const incoming = await response.json();
      if (disposed || version !== contextUrl.href || !valid(incoming) || incoming.date !== data.date) return;
      data = { ...incoming, meet: data.meet };
      clockAt = performance.now();
      serverAt = data.serverNow + (clockAt - started) / 2;
      render(pickRace(data.races, now()), follower.pinned);
      await tick();
      if (disposed || version !== contextUrl.href) return;
      const changed = data.races.filter(race => {
        const row = document.getElementById("round-" + race.id);
        return row?.dataset.renderedState && row.dataset.renderedState !== race.status;
      });
      if (changed.length) document.dispatchEvent(new CustomEvent("race-results-changed", {
        detail: { changed, date: data.date, meet: data.meet, mobile },
      }));
    } catch (_) { /* The local timer continues when the schedule request fails. */ }
    finally { clearTimeout(deadline); refreshing = false; }
  }
  document.addEventListener("race-follow-pin", event => {
    contextUrl = new URL(location.href);
    follower.pin(true, event.detail?.id || selectedId()); render(pickRace(data.races, now()), true);
  });
  document.addEventListener("race-follow-context", event => {
    let incoming;
    try { incoming = JSON.parse(event.detail.data); } catch (_) { return; }
    if (!valid(incoming)) return;
    data = incoming;
    contextUrl = new URL(event.detail.url, location.href);
    serverAt = data.serverNow; clockAt = performance.now(); pollAt = 0;
    follower.pin(manuallySelected(), selectedId());
    render(pickRace(data.races, now()), follower.pinned); tick(); refresh();
  });
  const restore = () => {
    contextUrl = new URL(location.href);
    follower.pin(manuallySelected(), selectedId());
    render(pickRace(data.races, now()), follower.pinned); tick();
  };
  window.addEventListener("hashchange", restore);
  window.addEventListener("popstate", restore);
  resume.addEventListener("click", () => {
    const url = new URL(location.href);
    url.searchParams.delete("race_id"); url.searchParams.delete("trial_id"); url.hash = "";
    history.replaceState(null, "", url);
    if (mobile) document.querySelectorAll("[data-schedule-selected]").forEach(item => {
      item.removeAttribute("data-schedule-selected");
      item.querySelector(".mobile-trial-summary")?.removeAttribute("aria-current");
    });
    contextUrl = url;
    const current = mobile && pickRace(data.races, now());
    if (current) {
      document.dispatchEvent(new CustomEvent("race-follow-mobile-selected", { detail: { id: current.id, reveal: true } }));
    }
    follower.pin(false, current?.id || null); tick(); pollAt = 0; refresh();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { tick(); refresh(); } });
  window.addEventListener("pageshow", () => { tick(); refresh(); });
  const timer = setInterval(() => { tick(); refresh(); }, 1000);
  window.addEventListener("pagehide", event => {
    requestController?.abort();
    if (!event.persisted) { disposed = true; clearInterval(timer); }
  });
  render(pickRace(data.races, now()), follower.pinned); tick(); refresh();
})();
