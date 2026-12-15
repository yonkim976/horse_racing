/* Race-scoped reading, comparison and replay. All personal state stays in this browser. */
(() => {
  "use strict";
  function initRaceAnalysis() {
  const root = document.querySelector("[data-race-workspace]");
  const node = document.getElementById("race-study-data");
  if (!root || !node || root.dataset.analysisInitialized === "true") return;
  root.dataset.analysisInitialized = "true";
  const lifecycle = new AbortController();
  let headerObserver;
  let toastTimer;
  root.addEventListener("analysis:unmount", () => {
    lifecycle.abort();
    headerObserver?.disconnect();
    clearTimeout(toastTimer);
  }, { once: true });
  const siteHeader = document.querySelector(".site-header");
  if (siteHeader) {
    const measureHeader = () => {
      const sticky = getComputedStyle(siteHeader).position === "sticky";
      root.style.setProperty("--ra-header-offset", sticky ? siteHeader.offsetHeight + "px" : "0px");
    };
    measureHeader();
    headerObserver = new ResizeObserver(measureHeader);
    headerObserver.observe(siteHeader);
  }
  let data;
  try { data = JSON.parse(node.textContent); } catch (_) { return; }
  if (!data.race || !Array.isArray(data.runners)) return;
  const runners = new Map(data.runners.map((r) => [Number(r.entry_id), r]));
  const key = "hr-race-study:v2:" + data.race.id;
  const escape = (value) => String(value ?? "—").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  const shown = (value) => value == null || value === "" ? "—" : escape(value);
  const read = (name) => { try { return localStorage.getItem(name); } catch (_) { return null; } };
  const write = (name, value) => { try { localStorage.setItem(name, value); return true; } catch (_) { return false; } };
  const firstFieldRunner = root.querySelector("[data-field-select]")?.dataset.selectRunner;
  const state = { selected: firstFieldRunner ? Number(firstFieldRunner) : data.runners[0]?.entry_id, compare: [], sameDistance: false, fieldMode: "single" };
  try {
    const saved = JSON.parse(read(key) || "null");
    if (saved && typeof saved === "object") {
      if (runners.has(saved.selected)) state.selected = saved.selected;
      if (Array.isArray(saved.compare)) state.compare = [...new Set(saved.compare)].filter((id) => runners.has(id)).slice(0, 4);
      state.sameDistance = saved.sameDistance === true;
      if (saved.fieldMode === "compare" && state.compare.length >= 2) state.fieldMode = "compare";
    }
  } catch (_) { /* A stale browser preference must not block records. */ }
  const params = new URLSearchParams(location.search);
  const requested = Number(params.get("entry"));
  const currentTab = root.dataset.analysisTabCurrent;
  let comparisonFull = false;
  if (runners.has(requested)) {
    state.selected = requested;
    if (currentTab === "field" && params.get("add_compare") === "1") {
      if (!state.compare.includes(requested)) {
        if (state.compare.length < 4) state.compare.push(requested);
        else comparisonFull = true;
      }
      state.fieldMode = state.compare.length >= 2 && !comparisonFull ? "compare" : "single";
    }
  }
  const hash = location.hash.match(/^#runner-(\d+)(?:-(history|trials|training|jockey))?$/);
  if (hash && runners.has(Number(hash[1]))) state.selected = Number(hash[1]);
  root.classList.add("is-enhanced");
  const analysisTabs = [...root.querySelectorAll("[data-analysis-tab]")];
  const analysisPanes = [...root.querySelectorAll("[data-analysis-pane]")];
  const legacyTabs = new Map([
    ["#forecast-panel", "forecast"], ["#field-overview", "field"],
    ["#runner-records", "records"], ["#pace-workbench", "pace"], ["#race-memo", "memo"]
  ]);
  function updateSelection(id, updateUrl) {
    root.dataset.selectedEntry = String(id);
    for (const tab of analysisTabs) {
      const dest = new URL(tab.href);
      dest.searchParams.set("entry", id);
      dest.searchParams.delete("add_compare");
      tab.href = dest.pathname + dest.search;
    }
    const recordFilter = root.querySelector(".ra-history-filter [name=entry]");
    if (recordFilter) recordFilter.value = id;
    if (!updateUrl) return;
    const url = new URL(location.href);
    url.searchParams.set("entry", id);
    url.searchParams.delete("add_compare");
    if (url.hash.startsWith("#runner-") && Number(url.hash.match(/^#runner-(\d+)/)?.[1]) !== id) url.hash = "";
    if (url.href === location.href) return;
    history.replaceState(history.state, "", url);
    document.dispatchEvent(new Event("analysis:url-change"));
  }
  function navigateAnalysis(url, push) {
    const navigation = new CustomEvent("analysis:navigate", {
      bubbles: true, cancelable: true, detail: { href: url.href, push },
    });
    if (root.dispatchEvent(navigation)) location.assign(url.href);
  }
  function showAnalysisTab(name, push = false) {
    if (!analysisTabs.some((tab) => tab.dataset.analysisTab === name)) name = "forecast";
    if (name !== root.dataset.analysisTabCurrent) {
      const url = new URL(push ? analysisTabs.find((item) => item.dataset.analysisTab === name).href : location.href);
      url.searchParams.set("tab", name);
      url.searchParams.set("race_id", data.race.id);
      if (push) url.hash = "";
      if (push && root.dataset.partialNavigation !== "true") {
        try { sessionStorage.setItem("hr-analysis-scroll", String(window.scrollY)); } catch (_) {}
      }
      navigateAnalysis(url, push);
      return;
    }
    analysisTabs.forEach((tab) => {
      if (tab.dataset.analysisTab === name) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    });
    analysisPanes.forEach((pane) => { pane.hidden = pane.dataset.analysisPane !== name; });
    // Carry the current tab through date, venue and round navigation.
    root.querySelectorAll(".ra-browser a[href], [data-analysis-tab]").forEach((link) => {
      const url = new URL(link.href, location.href);
      if (url.origin !== location.origin || url.pathname !== "/analysis") return;
      url.searchParams.set("tab", link.dataset.analysisTab || name);
      link.href = url.pathname + url.search + url.hash;
    });
    const dateTab = root.querySelector('.ra-date-form input[name="tab"]');
    if (dateTab) dateTab.value = name;
    if (push) {
      const url = new URL(location.href);
      url.searchParams.set("tab", name);
      url.searchParams.set("race_id", data.race.id);
      url.hash = "";
      if (url.href !== location.href) history.pushState(null, "", url);
    }
  }
  function restoreAnalysisTab() {
    const runnerHash = location.hash.match(/^#runner-(\d+)(?:-(history|trials|training|jockey))?$/);
    showAnalysisTab(runnerHash ? "records" : legacyTabs.get(location.hash) || new URL(location.href).searchParams.get("tab"));
    if (runnerHash) selectRunner(Number(runnerHash[1]), runnerHash[2], false);
  }
  root.querySelector(".ra-section-nav")?.addEventListener("keydown", (event) => {
    const index = analysisTabs.indexOf(event.target);
    if (index < 0) return;
    const last = analysisTabs.length - 1;
    const next = { ArrowLeft: index ? index - 1 : last, ArrowRight: index === last ? 0 : index + 1, Home: 0, End: last }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    analysisTabs[next].focus();
  });
  analysisTabs.forEach((tab) => tab.addEventListener("click", (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    showAnalysisTab(tab.dataset.analysisTab, true);
  }));
  if (root.dataset.partialNavigation !== "true") {
    window.addEventListener("popstate", restoreAnalysisTab, { signal: lifecycle.signal });
    window.addEventListener("hashchange", restoreAnalysisTab, { signal: lifecycle.signal });
  }
  showAnalysisTab(hash ? "records" : legacyTabs.get(location.hash) || new URL(location.href).searchParams.get("tab"));
  const save = () => write(key, JSON.stringify(state));
  function toast(message) {
    const el = root.querySelector("[data-analysis-toast]");
    el.textContent = message; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
  }
  function showTab(article, name) {
    if (!article) return;
    article.querySelectorAll("[data-record-tab]").forEach((b) => {
      const selected = b.dataset.recordTab === name;
      b.setAttribute("aria-selected", String(selected)); b.tabIndex = selected ? 0 : -1;
    });
    article.querySelectorAll("[data-record-pane]").forEach((pane) => { pane.hidden = pane.dataset.recordPane !== name; });
  }
  root.querySelectorAll("[data-dossier]").forEach((article) => {
    const runner = runners.get(Number(article.dataset.dossier));
    showTab(article, runner?.history_total ? "history" : "trials");
  });
  function selectRunner(id, tabName, emit = true, scroll = false) {
    const runner = runners.get(id);
    if (!runner) return;
    const changed = state.selected !== id;
    state.selected = id;
    updateSelection(id, (changed && currentTab !== "forecast") || params.has("add_compare"));
    root.querySelectorAll("[data-dossier]").forEach((article) => {
      article.classList.toggle("is-active", Number(article.dataset.dossier) === id);
    });
    root.querySelectorAll("[data-select-runner]").forEach((b) => {
      b.setAttribute("aria-pressed", String(Number(b.dataset.selectRunner) === id));
    });
    root.querySelectorAll("[data-field-entry]").forEach((row) => {
      row.classList.toggle("is-selected", Number(row.dataset.fieldEntry) === id);
    });
    renderComparison();
    if (tabName) showTab(root.querySelector('[data-dossier="' + id + '"]'), tabName);
    if (scroll) {
      save();
      const records = document.getElementById("runner-records");
      if (!records) {
        const url = new URL(location.href);
        url.searchParams.set("tab", "records");
        url.searchParams.set("race_id", data.race.id);
        url.hash = "runner-" + id + (tabName ? "-" + tabName : "");
        navigateAnalysis(url, true);
        return;
      }
      showAnalysisTab("records", true);
      records.scrollIntoView({ behavior: "auto", block: "start" });
    }
    save();
    if (emit) document.dispatchEvent(new CustomEvent("analysis:runner-select", { detail: { entryId: id, horseId: runner.horse_id } }));
  }
  root.addEventListener("click", (event) => {
    const select = event.target.closest("[data-select-runner]");
    if (select) {
      if (select.hasAttribute("data-field-select")) state.fieldMode = "single";
      const fromOverview = Boolean(select.closest("[data-field-table], [data-comparison-panel], [data-all-records-horse]"));
      selectRunner(Number(select.dataset.selectRunner), select.dataset.openTab, true, fromOverview);
    }
    const tab = event.target.closest("[data-record-tab]");
    if (tab) showTab(tab.closest("[data-dossier]"), tab.dataset.recordTab);
  });
  root.addEventListener("keydown", (event) => {
    const tab = event.target.closest("[data-record-tab]");
    if (!tab || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const tabs = [...tab.parentElement.querySelectorAll("[data-record-tab]")];
    let next = tabs.indexOf(tab) + (event.key === "ArrowRight" ? 1 : -1);
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = tabs.length - 1;
    const target = tabs[(next + tabs.length) % tabs.length];
    showTab(target.closest("[data-dossier]"), target.dataset.recordTab); target.focus();
  });
  document.addEventListener("analysis:runner-select", (event) => {
    if (Number(event.detail?.entryId) === state.selected) return;
    // Keep the board under the pointer when the record panel above changes height.
    const board = document.getElementById("pace-workbench");
    const before = (board?.getBoundingClientRect().top || 0);
    selectRunner(Number(event.detail?.entryId), null, false);
    const delta = (board?.getBoundingClientRect().top || 0) - before;
    if (delta) window.scrollBy({ top: delta, behavior: "instant" });
  }, { signal: lifecycle.signal });
  const sameDistance = root.querySelector("[data-same-distance]");
  if (sameDistance) sameDistance.checked = state.sameDistance;
  function filterOverview() {
    const count = root.querySelector("[data-overview-count]");
    if (!count) return;
    let total = 0;
    root.querySelectorAll("[data-all-records-horse]").forEach((group) => {
      const rows = [...group.querySelectorAll("[data-history-distance]")];
      const heading = group.querySelector("th[scope=rowgroup]");
      const visible = rows.filter((row) => {
        row.hidden = state.sameDistance && Number(row.dataset.historyDistance) !== data.race.distance;
        return !row.hidden;
      });
      // The row containing the horse name may be excluded by the filter.
      // Keep one rowgroup header attached to the first visible result.
      const first = visible[0] || rows[0];
      if (first && heading) {
        if (heading.parentElement !== first) first.prepend(heading);
        heading.rowSpan = Math.max(1, visible.length);
      }
      group.hidden = state.sameDistance && !visible.length;
      total += visible.length;
    });
    count.hidden = !state.sameDistance;
    count.textContent = total ? data.race.distance + "m 기록 " + total + "건"
      : "같은 거리의 기록이 없습니다. 거리 필터를 해제해 보세요.";
  }
  function filterHistory() {
    filterOverview();
    root.querySelectorAll("[data-dossier]").forEach((article) => {
      const rows = [...article.querySelectorAll("[data-history-distance]")];
      rows.forEach((row) => { row.hidden = state.sameDistance && Number(row.dataset.historyDistance) !== data.race.distance; });
      const count = article.querySelector("[data-history-count]");
      if (count) count.textContent = state.sameDistance
        ? data.race.distance + "m 기록 " + rows.filter((row) => !row.hidden).length + "건 · 불러온 최근 기록 안에서 필터링됩니다. 과거 이력이 더 있으면 60경주 펼치기를 이용하세요."
        : "날짜를 펼치면 코너 통과순위·기록과 출전 간격을 확인할 수 있습니다. 거리·주로 조건이 다른 총기록을 그대로 비교하지 마세요.";
    });
  }
  sameDistance?.addEventListener("change", () => { state.sameDistance = sameDistance.checked; filterHistory(); renderComparison(); save(); });
  function compactTrackCondition(value) {
    const labels = new Map([
      ["맑음", "맑"], ["흐림", "흐"], ["건조", "건"],
      ["양호", "양"], ["다습", "다"], ["포화", "포"], ["불량", "불"],
    ]);
    const conditions = [], moisture = [];
    String(value || "—").split(/\s*·\s*/).forEach((part) => {
      const text = part.trim();
      if (/^함수율/.test(text)) moisture.push(text.replace(/^함수율\s*/, "함"));
      else conditions.push(labels.get(text) || text);
    });
    return [conditions.join("·"), ...moisture].filter(Boolean).join(" ");
  }
  function weightDetail(label, value, previousValue, previousDate, kind) {
    const numeric = (text) => {
      const match = String(text || "").trim().match(/^(\d+(?:\.\d+)?)\s*kg$/);
      const weight = match ? Number(match[1]) : NaN;
      return Number.isFinite(weight) && weight > 0 ? weight : null;
    };
    const current = numeric(value), previous = numeric(previousValue);
    let change = "";
    if (current != null && previous != null) {
      const delta = Math.round((current - previous) * 10) / 10;
      const direction = delta > 0 ? " delta-up" : delta < 0 ? " delta-down" : "";
      const title = '직전 ' + (kind === 'trial' ? '주행심사' : '경주') + ' ' + previousDate + ' · ' + previousValue + ' 대비';
      change = ' <em class="ra-weight-change' + direction + '" title="' + escape(title) + '">(' + (delta > 0 ? '+' : '') + delta + ')</em>';
    }
    return '<span>' + escape(label + ' ' + (value || '—')) + change + '</span>';
  }
  function miniHistory(runner) {
    const byDate = (a, b) => b.date.localeCompare(a.date) || (b.race_number || b.number || 0) - (a.race_number || a.number || 0);
    const previousRecords = new Map();
    for (const records of [runner.history || [], runner.trials || []]) {
      const ordered = [...records].sort(byDate);
      ordered.forEach((record, index) => {
        const previous = ordered.slice(index + 1).find((past) =>
          !["출전제외", "출전취소", "경주제외", "경주취소", "취소"].includes(String(past.finish || "").replace(/\s+/g, "").replace(/^\d+·/, "")) &&
          !["심사제외", "심사취소"].includes(past.judgement));
        previousRecords.set(record, previous);
      });
    }
    const rows = [
      ...(runner.history || []).map((record) => ({ kind: "race", record })),
      ...(runner.trials || []).map((record) => ({ kind: "trial", record })),
    ].filter(({ record }) => !state.sameDistance || record.distance === data.race.distance)
      .sort((a, b) => byDate(a.record, b.record)).slice(0, 5);
    if (!rows.length) return '<p>해당 조건의 경주·주행심사 기록이 없습니다.</p>';
    const codes = ["S1F", "G3F", "G1F"];
    let hasRaw = false;
    const body = rows.map(({ kind, record: r }) => {
      const trial = kind === "trial";
      const grade = String(r.grade || "—");
      const condition = /^\d+(등급)?$/.test(grade)
        ? grade.replace(/등급$/, "") + "등급" : grade.replace(/등급$/, "");
      const number = r.horse_number != null ? String(r.horse_number) + "번" : "—";
      const sections = codes.map((code) => {
        const cell = r.section_details?.[code] || {};
        const valid = Number.isFinite(cell.time_ms) && cell.time_ms > 0;
        const raw = !valid && Number.isFinite(cell.raw_time_ms) && cell.raw_time_ms > 0;
        hasRaw ||= raw;
        const seconds = valid ? cell.time_ms / 1000 : raw ? cell.raw_time_ms / 1000 : null;
        return '<td data-section="' + code + '" title="' + escape([cell.label || code, cell.note].filter(Boolean).join(' · ')) + '">' +
          (seconds == null ? '—' : seconds.toFixed(1)) + (raw ? '<sup aria-label="원문 기록">*</sup>' : '') + '</td>';
      }).join('');
      const previous = previousRecords.get(r);
      const stoneNumber = Number(r.horse_number);
      const numberBadge = Number.isInteger(stoneNumber) && stoneNumber >= 1 && stoneNumber <= 18
        ? '<span class="ra-history-number"><span class="silk-number silk-' + stoneNumber + ' ra-history-stone" data-number="' + stoneNumber + '" title="당시 마번 ' + stoneNumber + '번">' + stoneNumber + '</span></span>'
        : '<span title="당시 마번">' + escape(number) + '</span>';
      const details = numberBadge + '<span>기수 ' + shown(r.jockey) + '</span>' +
        weightDetail('부중', r.carried_weight, previous?.carried_weight, previous?.date, kind) +
        weightDetail('마체중', r.body_weight, previous?.body_weight, previous?.date, kind);
      const judgement = trial ? '<small class="ra-recent-judgement" title="' + escape(r.reason || r.judgement || '') + '">' + shown(r.judgement) + (r.field_size ? ' · ' + shown(r.field_size) + '두' : '') + '</small>'
        : r.field_size ? '<small>/ ' + shown(r.field_size) + '두</small>' : '';
      return '<tbody data-recent-kind="' + kind + '"><tr><td class="ra-recent-date">' + escape(r.date.slice(2)) + '<small>' + shown(r.meet) + ' ' + shown(trial ? r.number : r.race_number) + (trial ? '차' : 'R') + '</small></td>' +
        '<td class="ra-recent-condition"><strong>' + shown(r.distance) + 'm · ' + (trial ? '<span class="ra-recent-trial-label">주행심사</span>' : escape(condition)) + '</strong><small title="' + escape(r.condition || '—') + '">' + escape(compactTrackCondition(r.condition)) + '</small></td>' +
        '<td><strong' + (!trial && r.valid_finish && r.finish_position <= 3 ? ' class="ra-placed"' : '') + '>' + shown(r.finish) + '</strong>' + judgement + '</td>' +
        '<td>' + shown(r.time) + '</td>' + sections + '</tr>' +
        '<tr class="ra-recent-details"><td colspan="7"><div>' + details +
        (r.video_url ? replayLink(r.video_url, runner.horse + ' · ' + r.date + (trial ? ' 주행심사' : ' 경주')) : '') + '</div></td></tr></tbody>';
    }).join("");
    return '<div class="ra-table-scroll ra-recent-history-scroll" tabindex="0" role="region" aria-label="' + escape(runner.horse) + ' 최근 경주·주행심사 기록표"><table class="ra-recent-races-table"><caption class="ra-sr-only">최근 5회 경주·주행심사 기록 · 최신순 · 구간 기록은 초 단위</caption><thead><tr>' +
      ['일자', '경주조건', '착순', '기록', ...codes].map((label) => '<th scope="col">' + label + '</th>').join('') +
      '</tr></thead>' + body + '</table></div>' +
      '<p class="ra-recent-history-note">구간 기록은 초 단위입니다.' + (hasRaw ? ' *는 기준 미확인 또는 비교 제외 원문 기록이며, 숫자에 마우스를 올리면 사유를 확인할 수 있습니다.' : '') + '</p>';
  }
  function formChip(value, placed = false) {
    const original = String(value);
    const status = original.replace(/\s+/g, "");
    const excluded = ["출전제외", "주행중지", "실격", "출전취소", "경주제외", "취소"].includes(status);
    const label = excluded ? "X" : status === "경주취소" ? "-" : original.replace(/^(\d+)위$/, "$1");
    const classes = [placed ? "placed" : "", /[가-힣]/.test(label) ? "ra-form-status" : ""].filter(Boolean).join(" ");
    const tooltip = label !== original && !/^\d+위$/.test(original)
      ? ' data-form-tooltip="' + escape(original) + '" tabindex="0" role="img" aria-label="' + escape(original) + '"' : '';
    return '<span' + (classes ? ' class="' + classes + '"' : '') + tooltip + '>' + escape(label) + '</span>';
  }
  function renderComparison() {
    const panel = root.querySelector("[data-comparison-panel]");
    if (!panel) return;
    const comparing = state.fieldMode === "compare" && state.compare.length >= 2;
    const list = (comparing ? state.compare : [state.selected]).map((id) => runners.get(id)).filter(Boolean);
    panel.hidden = !list.length;
    panel.classList.toggle("is-single", !comparing);
    root.querySelector("[data-comparison-count]").textContent = state.compare.length + "두";
    root.querySelectorAll("[data-field-mode]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.fieldMode === (comparing ? "compare" : "single")));
      if (button.dataset.fieldMode === "compare") button.disabled = state.compare.length < 2;
    });
    root.querySelectorAll("[data-clear-comparison]").forEach((button) => { button.disabled = !state.compare.length; });
    root.querySelector("[data-field-detail-status]").textContent = comparing
      ? list.length + "두를 나란히 비교합니다." : (list[0]?.horse || "") + " 요약 정보";
    const content = root.querySelector("[data-comparison-content]");
    content.style.setProperty("--compare-count", list.length || 1);
    content.innerHTML = list.map((r) => {
      const training = r.training_summary || {};
      const form = r.form_kind === "trial"
        ? (r.form_tokens || []).map((token) => formChip(token)).join("")
        : (r.history || []).slice(0, 5).map((past) => formChip(past.finish, past.valid_finish && past.finish_position <= 3)).join("");
      return '<article class="ra-compare-card" data-summary-entry="' + Number(r.entry_id) + '"><header><span class="silk-number silk-' + Number(r.number) + ' ra-stone" data-number="' + Number(r.number) + '">' + Number(r.number) + '</span><div><h3>' + escape(r.horse) + '</h3><p>' + escape(r.style) + ' · ' + escape(r.jockey) + ' 기수</p><p>' + escape(r.trainer) + ' 조교사 · ' + escape(r.state) + '</p></div></header>' +
        '<div class="ra-field-form"><span>' + (r.form_kind === "trial" ? '최근 주행심사' : '최근 착순') + '</span><span class="ra-form-chips">' + (form || '<span class="ra-no-form">자료 없음</span>') + '</span></div>' +
        '<dl><dt>부담중량</dt><dd>' + escape(r.weight) + '</dd>' + (r.rating && r.rating !== "—" ? '<dt>레이팅</dt><dd>' + escape(r.rating) + '</dd>' : '') + '<dt>직전 출전 간격</dt><dd>' + (r.metrics?.last_start_days == null ? "—" : Number(r.metrics.last_start_days) + "일") +
        '</dd><dt>동일거리 출전</dt><dd>' + Number(r.same_distance_starts) + '전</dd><dt>동일거리 최고</dt><dd>' + shown(r.metrics?.same_distance_best) +
        '</dd><dt>최근 28일 조교</dt><dd>' + Number(training.sessions || 0) + '회 · ' + shown(training.minutes) + '분</dd><dt>출발조교</dt><dd>' + Number(training.start_sessions || 0) + '회</dd><dt>기수와 정상완주 (365일)</dt><dd>' + Number(r.combination_stats?.starts || 0) + '전</dd></dl>' +
        '<h4>최근 기록 · 경주·주행심사' + (state.sameDistance ? ' / ' + data.race.distance + 'm' : '') + '</h4>' + miniHistory(r) +
        '<button type="button" class="ra-button" data-select-runner="' + r.entry_id + '">상세 기록 열기</button></article>';
    }).join("");
    root.querySelectorAll("[data-compare-entry]").forEach((b) => { b.checked = state.compare.includes(Number(b.dataset.compareEntry)); });
  }
  root.querySelectorAll("[data-compare-entry]").forEach((box) => box.addEventListener("change", () => {
    const id = Number(box.dataset.compareEntry);
    if (box.checked && state.compare.length >= 4) { box.checked = false; toast("최대 4두까지 나란히 비교할 수 있습니다."); return; }
    state.compare = box.checked ? [...new Set([...state.compare, id])] : state.compare.filter((value) => value !== id);
    state.fieldMode = state.compare.length >= 2 ? "compare" : "single";
    if (state.compare.length === 1) state.selected = state.compare[0];
    selectRunner(state.selected, null, false);
  }));
  root.querySelectorAll("[data-field-mode]").forEach((button) => button.addEventListener("click", () => {
    state.fieldMode = button.dataset.fieldMode === "compare" && state.compare.length >= 2 ? "compare" : "single";
    renderComparison(); save();
  }));
  root.querySelectorAll("[data-clear-comparison]").forEach((button) => button.addEventListener("click", () => { state.compare = []; state.fieldMode = "single"; renderComparison(); save(); }));
  const sortDirections = { number: true };
  root.querySelectorAll("[data-sort]").forEach((button) => button.addEventListener("click", () => {
    const field = button.dataset.sort; sortDirections[field] = !(sortDirections[field] ?? (field === "rating"));
    const direction = sortDirections[field] ? 1 : -1;
    const container = root.querySelector("[data-field-list]");
    if (!container) return;
    const rows = [...container.children].sort((a, b) => {
      const av = Number.parseFloat(a.dataset[field]), bv = Number.parseFloat(b.dataset[field]);
      if (!Number.isFinite(av)) return Number.isFinite(bv) ? 1 : 0;
      if (!Number.isFinite(bv)) return -1;
      return (av - bv) * direction;
    });
    rows.forEach((row) => container.appendChild(row));
    button.parentElement.querySelectorAll("[data-sort]").forEach((item) => item.setAttribute("aria-pressed", "false"));
    button.setAttribute("aria-pressed", "true");
    button.textContent = (field === "number" ? "마번" : "레이팅") + (direction === 1 ? " ↑" : " ↓");
  }));
  function allowedVideo(value) {
    try { const u = new URL(value); return u.origin === "https://kraplayer.starplayer.net" && u.pathname === "/kra/vod/starplayer.php" ? u.href : null; } catch (_) { return null; }
  }
  function replayLink(url, title) {
    const safe = allowedVideo(url);
    return safe ? '<a class="ra-video-link" href="' + escape(safe) + '" target="_blank" rel="noopener noreferrer" data-analysis-video data-video-title="' + escape(title) + '">▶ 영상</a>' : '<span>—</span>';
  }
  const dock = root.querySelector("[data-video-dock]");
  let lastVideoTrigger;
  root.addEventListener("click", (event) => {
    const link = event.target.closest("[data-analysis-video]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const url = allowedVideo(link.href);
    if (!url) return;
    event.preventDefault(); lastVideoTrigger = link;
    const popup = window.open(url, "horse-race-analysis-video", "popup,width=1260,height=760,resizable=yes,scrollbars=yes");
    if (popup) { popup.opener = null; popup.focus(); return; }
    root.querySelector("[data-video-heading]").textContent = link.dataset.videoTitle || "공식 경주 영상";
    root.querySelector("[data-video-popup]").href = url;
    dock.hidden = false;
    root.querySelector("[data-close-video]").focus({ preventScroll: true });
  });
  function closeVideo() {
    dock.hidden = true;
    if (lastVideoTrigger?.isConnected) lastVideoTrigger.focus({ preventScroll: true });
  }
  root.querySelector("[data-close-video]").addEventListener("click", closeVideo);
  root.querySelector("[data-video-popup]").addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const url = allowedVideo(event.currentTarget.href); if (!url) return;
    const popup = window.open(url, "horse-race-analysis-video", "popup,width=1260,height=760,resizable=yes,scrollbars=yes");
    if (popup) { popup.opener = null; event.preventDefault(); }
  });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !dock.hidden) closeVideo(); }, { signal: lifecycle.signal });
  function trainingHtml(r) {
    const rows = r.training || [], starts = r.start_training || [];
    const main = rows.length ? '<div class="ra-table-scroll"><table><thead><tr><th>일자</th><th>조교시간</th><th>구보</th><th>습보</th><th>기승자</th></tr></thead><tbody>' +
      rows.map((t) => '<tr><td>' + shown(t.date) + '</td><td>' + shown(t.duration_minutes) + '분</td><td>' + shown(t.canter_count) + '</td><td>' + shown(t.gallop_count) + '</td><td>' + shown(t.rider_display_label) + '</td></tr>').join("") + '</tbody></table></div>' :
      '<div class="ra-empty"><strong>최근 28일에 수집된 조교 기록이 없습니다.</strong><span>미수집 상태와 실제 조교 미실시는 구분할 수 없습니다.</span></div>';
    const start = starts.length ? '<div class="ra-panel-heading"><h2>출발조교</h2></div><div class="ra-table-scroll"><table><thead><tr><th>일자</th><th>기승자</th><th>비고</th></tr></thead><tbody>' +
      starts.map((t) => '<tr><td>' + shown(t.date) + '</td><td>' + shown(t.rider) + '</td><td>' + shown(t.remark) + (t.location ? ' · ' + shown(t.location) : '') + '</td></tr>').join("") + '</tbody></table></div>' : '';
    return main + start;
  }
  const rate = (value) => typeof value === "number" && Number.isFinite(value) ? value.toFixed(1) + "%" : "—";
  function statRow(label, value) {
    const width = typeof value === "number" && Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
    return '<div class="ra-stat-row"><span>' + label + '</span><div class="ra-stat-bar"><i style="width:' + width + '%"></i></div><strong>' + rate(value) + '</strong></div>';
  }
  data.runners.forEach((r) => {
    const training = root.querySelector('[data-training-content="' + r.entry_id + '"]');
    if (training) training.innerHTML = trainingHtml(r);
    const jockey = root.querySelector('[data-jockey-content="' + r.entry_id + '"]');
    if (jockey) {
      const j = r.jockey_stats || {}, c = r.combination_stats || {};
      jockey.innerHTML = '<div class="ra-jockey-grid"><section><h4>' + escape(r.jockey) + '</h4><p>대상 경주일 이전 365일 · 정상완주 ' + Number(j.starts || 0) + '전</p><p>우승 ' + Number(j.wins || 0) + '회 · 3위 이내 ' + Number(j.top3 || 0) + '회</p>' + statRow("우승률", j.win_rate) + statRow("3위 이내", j.top3_rate) + '</section>' +
        '<section><h4>' + escape(r.horse) + ' × ' + escape(r.jockey) + '</h4><p>같은 말·기수 조합 · 이전 365일 정상완주 ' + Number(c.starts || 0) + '전</p><p>우승 ' + Number(c.wins || 0) + '회 · 3위 이내 ' + Number(c.top3 || 0) + '회</p>' + statRow("우승률", c.win_rate) + statRow("3위 이내", c.top3_rate) + '</section></div><p class="ra-footnote">수집된 정상 완주만 집계하며 중지·실격 등은 제외합니다. 표본 수와 거리·등급 구성을 함께 확인하세요. 조합 이력이 없으면 비율을 추정해 채우지 않습니다.</p>';
    }
  });
  const memo = root.querySelector("[data-race-memo]");
  const memoState = root.querySelector("[data-race-memo-state]");
  const memoKey = "hr-race-study:note:" + data.race.id;
  if (memo) memo.value = read(memoKey) || "";
  memo?.addEventListener("input", () => {
    memoState.textContent = write(memoKey, memo.value) ? "이 브라우저에 저장됨" : "브라우저 저장 불가 · 내용을 복사해 보관하세요";
  });
  selectRunner(state.selected, hash?.[2], false);
  if (comparisonFull) toast("이미 4두를 담았습니다. 한 마리를 뺀 뒤 선택한 말을 담아 주세요.");
  window.initAnalysisPrediction?.(root);
  const activeRound = root.querySelector(".ra-rounds .active");
  if (activeRound) {
    const strip = activeRound.parentElement;
    strip.scrollLeft = activeRound.offsetLeft - strip.offsetLeft - (strip.clientWidth - activeRound.offsetWidth) / 2;
  }
  const choice = root.querySelector(".ra-horse-rail [aria-pressed=true], .ra-field-list .is-selected");
  if (choice) {
    const rail = choice.parentElement;
    rail.scrollLeft = choice.offsetLeft - rail.offsetLeft - (rail.clientWidth - choice.offsetWidth) / 2;
    rail.scrollTop = choice.offsetTop - rail.offsetTop - (rail.clientHeight - choice.offsetHeight) / 2;
  }
  filterHistory();
  if (hash?.[2]) document.getElementById("runner-" + state.selected)?.scrollIntoView({ block: "start" });
  }
  document.addEventListener("analysis:mount", initRaceAnalysis);
  initRaceAnalysis();
})();
