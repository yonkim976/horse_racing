(() => {
  const titles = [...document.querySelectorAll("[data-fit-article-title]")];
  if (!titles.length) return;

  const pending = new Set();
  const widths = new WeakMap();
  let frame = 0;

  function fitTitles() {
    frame = 0;
    const visible = [...pending].filter(title => title.clientWidth > 0);
    pending.clear();

    for (const title of visible) {
      title.style.removeProperty("font-size");
      title.classList.add("race-article-title-measuring");
    }

    const range = document.createRange();
    const sizes = visible.map(title => {
      range.selectNodeContents(title);
      const contentWidth = range.getBoundingClientRect().width;
      if (contentWidth <= title.clientWidth) return null;

      const preferred = Number.parseFloat(getComputedStyle(title).fontSize);
      const minimum = Number(title.dataset.fitArticleTitle);
      return Math.max(minimum, Math.floor(preferred * title.clientWidth / contentWidth));
    });

    visible.forEach((title, index) => {
      title.classList.remove("race-article-title-measuring");
      if (sizes[index] !== null) title.style.fontSize = `${sizes[index]}px`;
    });
  }

  function schedule(elements) {
    for (const title of elements) pending.add(title);
    if (pending.size && !frame) frame = requestAnimationFrame(fitTitles);
  }

  const resize = new ResizeObserver(entries => {
    const changed = [];
    for (const {target, contentRect} of entries) {
      if (widths.get(target) === contentRect.width) continue;
      widths.set(target, contentRect.width);
      changed.push(target);
    }
    schedule(changed);
  });

  for (const title of titles) resize.observe(title);
  document.fonts.ready.then(() => schedule(titles));
})();
