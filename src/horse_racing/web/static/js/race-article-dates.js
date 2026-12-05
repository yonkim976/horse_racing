(() => {
  const tabList = document.querySelector("[data-article-date-tabs]");
  const panel = document.getElementById("article-days");
  if (!tabList || !panel) return;

  const tabs = Array.from(tabList.querySelectorAll("a"));
  const days = Array.from(panel.children);
  const defaultHash = `#day-${tabList.dataset.defaultDay}`;
  const defaultTab = tabs.find(tab => tab.hash === defaultHash);
  const calendar = document.getElementById("article-archive-calendar");
  const archiveOpeners = [...document.querySelectorAll("[data-article-archive-open]")];
  let selectedHash;

  tabList.setAttribute("role", "tablist");
  panel.tabIndex = 0;
  for (const tab of tabs) {
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panel.id);
  }

  function select(hash) {
    const day = days.find(item => `#${item.id}` === hash);
    if (!day) return;
    selectedHash = hash;
    const tab = tabs.find(item => item.hash === hash);
    for (const item of tabs) {
      item.setAttribute("aria-selected", String(item === tab));
      item.tabIndex = item === (tab || defaultTab) ? 0 : -1;
    }
    panel.setAttribute("role", tab ? "tabpanel" : "region");
    panel.setAttribute("aria-labelledby", tab ? tab.id : day.getAttribute("aria-labelledby"));
    for (const item of days) item.hidden = item !== day;
  }

  function activate(hash) {
    select(hash);
    if (location.hash !== hash) history.pushState(null, "", hash);
  }

  function selectFromUrl() {
    const hash = days.some(day => `#${day.id}` === location.hash) ? location.hash : defaultHash;
    select(hash);
  }

  tabList.addEventListener("click", event => {
    const tab = event.target.closest("a");
    if (!tab || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    activate(tab.hash);
  });

  tabList.addEventListener("keydown", event => {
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
