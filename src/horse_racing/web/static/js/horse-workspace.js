(() => {
  const dialog = document.querySelector('#saved');
  if (!dialog) return;
  const { directory, role, savedLabel } = dialog.dataset;
  const path = '/' + directory;
  const horses = directory === 'horses';
  const directoryPaths = horses ? ['/horses', '/horses/list'] : [path];
  if ('ResizeObserver' in window) {
    const watch = new ResizeObserver(entries => {
      for (const entry of entries) {
        const region = entry.target.closest('.starts-scroll, .people-results');
        const wide = region.scrollWidth > region.clientWidth + 1;
        region.toggleAttribute('data-wide', wide);
        if (wide) region.tabIndex = 0;
        else region.removeAttribute('tabindex');
      }
    });
    document.querySelectorAll('.starts-scroll, .starts-scroll table, .people-results, .people-results table').forEach(el => watch.observe(el));
  }
  const tabs = document.querySelector('#directory-tabs');
  if (tabs) {
    // Preserve ordinary links and browser history, including taps that open a new tab.
    const compact = matchMedia('(max-width: 1100px)');
    const current = tabs.querySelector('[aria-current]');
    const links = document.querySelectorAll(
      '#directory-tabs a, .jockey-detail-periods a, .unit .between a[href*="tab="]'
    );
    function updateLinks() {
      for (const link of links) {
        if (link.pathname !== location.pathname) continue;
        link.hash = compact.matches ? tabs.id : '';
      }
    }
    function fitTabs() {
      if (current && tabs.scrollWidth > tabs.clientWidth) {
        tabs.scrollLeft = current.offsetLeft - (tabs.clientWidth - current.offsetWidth) / 2;
      }
    }
    updateLinks();
    compact.addEventListener('change', updateLinks);
    fitTabs();
    if ('ResizeObserver' in window) new ResizeObserver(fitTabs).observe(tabs);
    else window.addEventListener('resize', fitTabs);
  }
  const back = document.querySelector('#back');
  if (back && document.referrer) {
    const prev = new URL(document.referrer);
    const returnKey = 'mapilog-' + directory + '-return';
    let from = null;
    if (prev.origin === location.origin && directoryPaths.includes(prev.pathname)) {
      from = prev;
      try { sessionStorage.setItem(returnKey, prev.href); } catch {}
    } else if (prev.origin === location.origin && prev.pathname === location.pathname) {
      try { from = new URL(sessionStorage.getItem(returnKey)); } catch {}
    }
    if (from?.origin === location.origin && directoryPaths.includes(from.pathname)) {
      const overview = from.pathname === '/horses' && !from.searchParams.get('q');
      back.href = from.pathname + from.search + (overview ? '#overview' : '#results');
      back.textContent = overview ? '‹ 마필 검색' : (from.searchParams.get('q') || horses ? '‹ 검색 결과' : '‹ ' + role + ' 목록');
    }
  }
  const key = 'mapilog-' + directory + '-v1';
  const opener = document.querySelector('[data-open]');
  const list = dialog.querySelector('ul');
  const notice = document.querySelector('.notice');
  let timer;
  function notify(text) {
    clearTimeout(timer);
    notice.textContent = text;
    timer = setTimeout(() => { notice.textContent = ''; },3200);
  }
  function load(storageKey = key) {
    try {
      const rows = JSON.parse(localStorage.getItem(storageKey) || '[]');
      return rows.filter(row => row && typeof row.id === 'string' && typeof row.name === 'string');
    } catch { return []; }
  }
  const visitsKey = 'mapilog-recent-' + directory + '-v1';
  const visits = document.querySelector('.visits');
  const current = document.querySelector('.dossier .save');
  if (current) {
    const { id, name } = current.dataset;
    const latest = [{ id, name }, ...load(visitsKey).filter(row => row.id !== id)].slice(0, 5);
    try { localStorage.setItem(visitsKey, JSON.stringify(latest)); } catch { /* private browsing */ }
  }
  function displayName(row, rows) {
    const duplicate = !horses && rows.some(item => item.id !== row.id && item.name === row.name);
    const number = row.id.startsWith('text:') ? '공식 번호 미확인' : row.id;
    return duplicate ? row.name + ' (' + number + ')' : row.name;
  }
  function drawVisits() {
    if (!visits) return;
    const history = load(visitsKey).slice(0, 5);
    const entries = visits.querySelector('ul');
    entries.replaceChildren();
    visits.hidden = !history.length;
    for (const row of history) {
      const li = document.createElement('li');
      const link = document.createElement('a');
      link.href = path + '/' + encodeURIComponent(row.id);
      link.textContent = displayName(row, history);
      li.append(link);
      entries.append(li);
    }
  }
  visits?.querySelector('[data-clear-visits]').addEventListener('click', () => {
    try { localStorage.removeItem(visitsKey); }
    catch { notify('조회 기록을 지울 수 없습니다. 브라우저 설정을 확인해 주세요.'); return; }
    drawVisits();
    document.querySelector('.grade-grid tfoot td:last-child a, .people-workspace #q')?.focus({preventScroll:true});
    notify('최근 조회 기록을 지웠습니다.');
  });
  function draw() {
    drawVisits();
    const rows = load();
    opener.hidden = false;
    opener.querySelector('b').textContent = rows.length;
    document.querySelectorAll('.save').forEach(button => {
      const on = rows.some(r => r.id === button.dataset.id);
      button.hidden = false;
      button.setAttribute('aria-pressed', String(on));
      button.setAttribute('aria-label',button.dataset.name + ' ' + savedLabel + ' ' + (on?'해제':'등록'));
      if (button.querySelector('span')) button.querySelector('span').textContent = savedLabel + (on ? ' 해제' : ' 등록');
    });
    list.replaceChildren();
    for (const row of rows) {
      const li = document.createElement('li');
      const link = document.createElement('a');
      link.href = path + '/' + encodeURIComponent(row.id);
      link.textContent = displayName(row, rows);
      const remove = document.createElement('button');
      remove.textContent = '해제';
      remove.setAttribute('aria-label',link.textContent + ' ' + savedLabel + ' 해제');
      remove.addEventListener('click',()=>{
        toggle(row);
        (list.querySelector('button') || dialog.querySelector('button')).focus();
      });
      li.append(link,remove);
      list.append(li);
    }
    if (!rows.length) list.textContent = (horses ? '마명' : '이름') + ' 옆 별을 누르면 여기에 모아 볼 수 있습니다.';
  }
  function toggle(row) {
    const saved = load();
    const on = saved.some(r => r.id === row.id);
    const next = on ? saved.filter(r => r.id !== row.id) : [row,...saved];
    try { localStorage.setItem(key, JSON.stringify(next)); }
    catch { notify('저장할 수 없습니다. 브라우저의 저장 설정을 확인해 주세요.'); return; }
    draw();
    notify(row.name + ' ' + savedLabel + (on ? ' 해제' : ' 등록 완료'));
  }
  opener.addEventListener('click',()=>{draw();dialog.showModal()});
  document.querySelectorAll('.save').forEach(b => b.addEventListener('click',()=>{
    toggle({id:b.dataset.id,name:b.dataset.name});
  }));
  window.addEventListener('storage',draw);
  window.addEventListener('pageshow',draw);
  draw();
})();
