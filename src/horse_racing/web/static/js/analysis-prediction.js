(() => {
  "use strict";

  window.initAnalysisPrediction = function initAnalysisPrediction(workspace) {
    const prediction = workspace?.querySelector("[data-analysis-prediction]");
    const tableBody = prediction?.querySelector("[data-ap-rows]");
    if (!tableBody || prediction.dataset.apReady) return;
    prediction.dataset.apReady = "true";

    const profiles = new Map([...prediction.querySelectorAll("[data-ap-profile]")]
      .map((profile) => [profile.dataset.apProfile, profile]));
    const entries = [...tableBody.querySelectorAll("[data-ap-entry]")].map((row) => ({
      id: row.dataset.apEntry,
      row,
      button: row.querySelector("[data-ap-pick]"),
      inline: row.nextElementSibling,
      profile: profiles.get(row.dataset.apEntry),
      number: Number(row.dataset.apNumber),
      scratched: row.classList.contains("ap-scratched"),
      ranks: { win: Number(row.dataset.apWinRank), place: Number(row.dataset.apPlaceRank) },
    }));
    const headers = prediction.querySelectorAll("[data-ap-sort-header]");
    const announcement = prediction.querySelector("[data-ap-announcement]");
    const entryInput = prediction.querySelector('#ap-sort_prob-form input[name="entry"]');
    const sortInput = prediction.querySelector('#ap-entry-form input[name="sort_prob"]');
    const evidenceTable = prediction.querySelector(".ap-evidence .table-scroll");
    if (evidenceTable) {
      evidenceTable.tabIndex = 0;
      evidenceTable.setAttribute("role", "region");
      evidenceTable.setAttribute("aria-label", "전체 출전마 예측 근거 표");
    }

    let selected = entries.find((entry) => entry.row.hasAttribute("data-ap-current"));
    let metric = prediction.dataset.apSort;
    if (!selected) return;

    function updateLinks() {
      const links = workspace.querySelectorAll("a[data-analysis-tab][href], a[data-analysis-action][href]");
      links.forEach((link) => {
        const url = new URL(link.href, location.href);
        if (url.origin !== location.origin || url.pathname !== "/analysis") return;
        url.searchParams.set("sort_prob", metric);
        if (link.hasAttribute("data-analysis-tab")) {
          url.searchParams.set("entry", selected.id);
          url.searchParams.delete("add_compare");
        }
        link.href = url.pathname + url.search + url.hash;
      });
      entryInput.value = selected.id;
      sortInput.value = metric;
    }

    function remember() {
      const url = new URL(location.href);
      url.searchParams.set("entry", selected.id);
      url.searchParams.set("sort_prob", metric);
      if (url.href === location.href) return;
      history.replaceState(history.state, "", url);
      document.dispatchEvent(new CustomEvent("analysis:url-change"));
    }

    function reportSelection() {
      workspace.dataset.selectedEntry = selected.id;
      document.dispatchEvent(new CustomEvent("analysis:runner-select", {
        detail: { entryId: Number(selected.id) },
      }));
    }

    function applySelection(entry, active) {
      entry.row.toggleAttribute("data-ap-current", active);
      entry.button.setAttribute("aria-pressed", String(active));
      entry.inline.hidden = !active;
      entry.profile.hidden = !active;
    }

    function selectEntry(entry) {
      if (entry !== selected) {
        applySelection(selected, false);
        applySelection(entry, true);
        selected = entry;
        reportSelection();
      }
      updateLinks();
      remember();
      announcement.textContent = `${entry.number}번 ${entry.button.querySelector("strong").textContent} 선택`;
      if (entry.inline.getClientRects().length) {
        entry.inline.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
      }
    }

    function sortEntries(key) {
      if (key !== metric) {
        metric = key;
        prediction.dataset.apSort = key;
        headers.forEach((header) => {
          const active = header.dataset.apSortHeader === key;
          if (active) header.setAttribute("aria-sort", "descending");
          else header.removeAttribute("aria-sort");
          header.querySelector("button")?.setAttribute("aria-pressed", String(active));
        });
        const ordered = [...entries].sort((first, second) =>
          Number(first.scratched) - Number(second.scratched)
          || first.ranks[key] - second.ranks[key]
          || first.number - second.number);
        tableBody.append(...ordered.flatMap(({ row, inline }) => [row, inline]));
      }
      updateLinks();
      remember();
      announcement.textContent = `${key === "win" ? "우승" : "입상"} 확률이 높은 순으로 정렬했습니다.`;
    }

    prediction.addEventListener("click", (event) => {
      const button = event.target.closest?.("button");
      if (button?.hasAttribute("data-ap-sort-button")) {
        event.preventDefault();
        sortEntries(button.dataset.apSortButton);
      } else if (button?.hasAttribute("data-ap-pick")) {
        const entry = entries.find((item) => item.button === button);
        if (!entry) return;
        event.preventDefault();
        selectEntry(entry);
      }
    });

    reportSelection();
    updateLinks();
  };
})();
