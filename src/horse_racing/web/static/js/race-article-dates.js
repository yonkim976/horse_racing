(() => {
  const tabList = document.querySelector("[data-article-date-tabs]");
  const panel = document.getElementById("article-days");
  if (!tabList || !panel) return;

  const tabs = Array.from(tabList.querySelectorAll("a"));
  const allTab = tabs[0];
  const days = Array.from(panel.children);
  let selectedTab = allTab;

  tabList.setAttribute("role", "tablist");
  panel.setAttribute("role", "tabpanel");
  panel.tabIndex = 0;
  for (const tab of tabs) {
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panel.id);
  }

  function revealSelectedTab() {
    if (tabList.scrollWidth <= tabList.clientWidth) return;

    const start = tabList.getBoundingClientRect().left + tabList.clientLeft;
    const end = start + tabList.clientWidth;
    const { left, right } = selectedTab.getBoundingClientRect();
    if (left < start) tabList.scrollLeft += left - start;
    else if (right > end) tabList.scrollLeft += right - end;
  }

  function select(tab) {
    selectedTab = tab;
    for (const item of tabs) {
      item.setAttribute("aria-selected", String(item === tab));
      item.tabIndex = item === tab ? 0 : -1;
    }
    panel.setAttribute("aria-labelledby", tab.id);
    for (const day of days) {
      day.hidden = tab !== allTab && tab.hash !== `#${day.id}`;
    }

    revealSelectedTab();
  }

  function activate(tab) {
    select(tab);
    if (location.hash !== tab.hash) history.pushState(null, "", tab.hash);
  }

  function selectFromUrl() {
    select(tabs.find(tab => tab.hash === location.hash) || allTab);
  }

  for (const tab of tabs) {
    tab.addEventListener("click", event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      activate(tab);
    });
  }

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
    activate(tabs[next]);
  });

  selectFromUrl();
  document.fonts.ready.then(revealSelectedTab);
  window.addEventListener("resize", revealSelectedTab);
  window.addEventListener("popstate", selectFromUrl);
  window.addEventListener("hashchange", selectFromUrl);
})();
