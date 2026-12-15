(() => {
  const tabList = document.querySelector("[data-article-date-tabs]");
  const panel = document.getElementById("article-days");
  if (!tabList || !panel) return;

  const toolbar = tabList.parentElement;
  const tabs = [...toolbar.querySelectorAll("a")];
  const days = [...panel.children];
  const defaultHash = "#day-" + tabList.dataset.initialDay;
  const calendar = document.getElementById("article-archive-calendar");
  const archiveOpeners = [...document.querySelectorAll("[data-article-archive-open]")];
  const kinds = document.querySelector(".edition-kinds");
  const tools = document.querySelector(".edition-tools");
  const status = tools.querySelector("[role=status]");
  const venues = tools.querySelector(".edition-venues");
  const notes = document.getElementById("edition-notes");
  const empty = document.querySelector(".edition-no-match");
  let selectedHash;
  let kind;
  panel.tabIndex = -1;
  kinds.hidden = false;
  tools.hidden = false;

  function selectFromUrl() {
    const params = new URLSearchParams(location.search);
    kind = [...kinds.children].find(item => item.dataset.kind === params.get("kind"))?.dataset.kind || "all";
    const day = days.find(item => "#" + item.id === location.hash)
      || days.find(item => "#" + item.id === defaultHash);
    selectedHash = "#" + day.id;
    const reviews = kind === "review";
    const stories = kind === "note";
    toolbar.hidden = reviews || stories;
    panel.hidden = stories;
    notes.hidden = !stories;
    for (const button of kinds.children) button.setAttribute("aria-pressed", button.dataset.kind === kind);
    for (const tab of tabs) {
      if (tab.hash === selectedHash) tab.setAttribute("aria-current", "date");
      else tab.removeAttribute("aria-current");
    }

    // Reviews cover multiple race days. Only offer venues with matching articles.
    const groups = [];
    const available = new Set();
    let count = 0;
    for (const section of days) {
      section.hidden = stories || (!reviews && section !== day);
      if (section.hidden) continue;
      for (const group of section.querySelectorAll(".race-articles-venue")) {
        let matches = 0;
        for (const row of group.querySelectorAll("[data-article-kind]")) {
          row.hidden = kind !== "all" && row.dataset.articleKind !== kind;
          if (!row.hidden) matches++;
        }
        group.hidden = !matches;
        if (matches) {
          available.add(group.dataset.racecourse);
          groups.push({ group, matches });
        }
      }
    }
    const venue = available.has(params.get("venue")) ? params.get("venue") : "";
    for (const button of venues.children) {
      button.hidden = !!button.dataset.venue && !available.has(button.dataset.venue);
      button.setAttribute("aria-pressed", button.dataset.venue === venue);
    }
    venues.hidden = available.size < 2;
    for (const { group, matches } of groups) {
      group.hidden = !!venue && group.dataset.racecourse !== venue;
      if (!group.hidden) count += matches;
    }
    if (reviews) {
      for (const section of days) section.hidden = !section.querySelector(".race-articles-venue:not([hidden])");
    }
    empty.hidden = stories || count > 0 || (!reviews && !!day.querySelector(".race-articles-empty-day"));
    const label = reviews ? "전체 기간 복기" : day.querySelector("h2").textContent;
    status.textContent = stories ? "기획 분석 · " + notes.querySelectorAll("a").length + "편"
      : label + " · " + count + "편";
    panel.classList.toggle("edition-reviews", reviews);
    panel.classList.toggle("edition-filtered", !empty.hidden);
    panel.classList.add("edition-ready");
  }

  function activate(hash, filter = kind, venue = "") {
    const url = new URL(location.href);
    url.hash = hash;
    if (filter === "all") url.searchParams.delete("kind");
    else url.searchParams.set("kind", filter);
    if (venue) url.searchParams.set("venue", venue);
    else url.searchParams.delete("venue");
    if (url.href !== location.href) history.pushState(null, "", url);
    selectFromUrl();
  }

  kinds.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button) activate(selectedHash, button.dataset.kind);
  });
  venues.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button) activate(selectedHash, kind, button.dataset.venue);
  });
  empty.querySelector("button").addEventListener("click", () => {
    activate(defaultHash, "all");
    kinds.firstElementChild.focus();
  });
  function handleDate(event) {
    const link = event.target.closest('a[href^="#day-"]');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    activate(link.hash, panel.contains(link) ? "all" : kind);
    if (panel.contains(link)) panel.focus();
  }
  toolbar.addEventListener("click", handleDate);
  panel.addEventListener("click", handleDate);
  toolbar.addEventListener("keydown", event => {
    const current = tabs.indexOf(event.target);
    if (current < 0) return;
    const next = {
      ArrowLeft: (current + tabs.length - 1) % tabs.length,
      ArrowRight: (current + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
      " ": current,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    tabs[next].focus();
    activate(tabs[next].hash);
  });
  selectFromUrl();
  window.addEventListener("popstate", selectFromUrl);
  window.addEventListener("hashchange", selectFromUrl);

  if (!calendar || typeof calendar.showModal !== "function") return;
  const dates = new Set(JSON.parse(document.getElementById("article-archive-dates").textContent));
  const months = [...new Set([...dates].map(day => day.slice(0, 7)))].reverse();
  const monthSelect = calendar.querySelector("#article-calendar-month");
  const grid = calendar.querySelector("[data-article-calendar-grid]");

  for (const key of months) {
    const [year, month] = key.split("-").map(Number);
    monthSelect.add(new Option(`${year}년 ${month}월`, key));
  }

  function renderMonth() {
    const key = monthSelect.value;
    const [year, month] = key.split("-").map(Number);
    const firstWeekday = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
    const dayCount = new Date(Date.UTC(year, month, 0)).getUTCDate();
    const cells = document.createDocumentFragment();
    for (let index = 0; index < firstWeekday; index++) {
      cells.append(document.createElement("span"));
    }
    for (let day = 1; day <= dayCount; day++) {
      const value = `${key}-${String(day).padStart(2, "0")}`;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "calendar-day";
      button.textContent = String(day);
      button.disabled = !dates.has(value);
      button.setAttribute("aria-label", `${year}년 ${month}월 ${day}일`);
      if (!button.disabled) {
        button.classList.add("has-event");
        button.dataset.articleDay = value;
        if (selectedHash === `#day-${value}`) {
          button.classList.add("selected");
          button.setAttribute("aria-current", "date");
        }
      }
      cells.append(button);
    }
    grid.replaceChildren(cells);
  }

  for (const opener of archiveOpeners) {
    opener.hidden = false;
    opener.addEventListener("click", () => {
      const date = selectedHash.slice(5);
      monthSelect.value = dates.has(date) ? date.slice(0, 7) : months[0];
      renderMonth();
      calendar.showModal();
    });
  }
  monthSelect.addEventListener("change", renderMonth);
  grid.addEventListener("click", event => {
    const day = event.target.closest("[data-article-day]")?.dataset.articleDay;
    if (!day) return;
    calendar.close();
    activate(`#day-${day}`);
    panel.focus({ preventScroll: true });
  });
})();
