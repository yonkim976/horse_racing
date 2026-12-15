(() => {
  document.querySelectorAll("[data-horse-history]").forEach((root) => {
    const tablist = root.querySelector("[data-horse-history-tabs]");
    if (!tablist) {
      return;
    }

    const tabs = [...tablist.querySelectorAll("[data-horse-history-tab]")];
    const panels = tabs.map((tab) => document.getElementById(tab.hash.slice(1)));
    if (tabs.length === 0 || panels.some((panel) => !root.contains(panel))) {
      return;
    }

    tablist.setAttribute("role", "tablist");
    tabs.forEach((tab, index) => {
      const panel = panels[index];
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);
      panel.tabIndex = 0;
    });

    const select = (activeIndex) => {
      const previousPanel = panels.find((panel) => !panel.hidden);
      const moveFocus = previousPanel !== panels[activeIndex]
        && previousPanel?.contains(document.activeElement);

      tabs.forEach((tab, index) => {
        const active = index === activeIndex;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        panels[index].hidden = !active;
      });

      if (moveFocus) {
        tabs[activeIndex].focus({ preventScroll: true });
      }
    };

    const syncWithLocation = () => {
      const index = tabs.findIndex((tab) => tab.hash === window.location.hash);
      select(index === -1 ? 0 : index);
    };

    const navigate = (index) => {
      const hash = tabs[index].hash;
      if (hash !== window.location.hash) {
        window.history.pushState(window.history.state, "", hash);
      }
      select(index);
    };

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", (event) => {
        if (event.defaultPrevented || event.button !== 0 || event.altKey
            || event.ctrlKey || event.metaKey || event.shiftKey) {
          return;
        }
        event.preventDefault();
        navigate(index);
      });

      tab.addEventListener("keydown", (event) => {
        let nextIndex;
        switch (event.key) {
          case "ArrowLeft":
            nextIndex = (index + tabs.length - 1) % tabs.length;
            break;
          case "ArrowRight":
            nextIndex = (index + 1) % tabs.length;
            break;
          case "Home":
            nextIndex = 0;
            break;
          case "End":
            nextIndex = tabs.length - 1;
            break;
          case " ":
            event.preventDefault();
            navigate(index);
            return;
          default:
            return;
        }
        event.preventDefault();
        tabs[nextIndex].focus({ preventScroll: true });
      });
    });

    window.addEventListener("popstate", syncWithLocation);
    window.addEventListener("hashchange", syncWithLocation);
    syncWithLocation();

    const setScrollAccess = (scroll) => {
      const overflow = scroll.clientWidth > 0 && scroll.scrollWidth > scroll.clientWidth;
      scroll.toggleAttribute("data-overflow", overflow);
      if (overflow) {
        scroll.tabIndex = 0;
        scroll.setAttribute("role", "region");
        scroll.setAttribute("aria-label", scroll.querySelector("table").getAttribute("aria-label"));
      } else {
        scroll.removeAttribute("tabindex");
        scroll.removeAttribute("role");
        scroll.removeAttribute("aria-label");
      }
    };

    const observer = new ResizeObserver((entries) => {
      entries.forEach(({ target }) => setScrollAccess(target.closest("[data-history-scroll]")));
    });
    root.querySelectorAll("[data-history-scroll]").forEach((scroll) => {
      observer.observe(scroll);
      observer.observe(scroll.querySelector("table"));
    });
  });
})();
