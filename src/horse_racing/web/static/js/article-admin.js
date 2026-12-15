(() => {
  const importForm = document.querySelector('#article-import');
  if (importForm) {
    const picker = document.querySelector('#article-import-file');
    const button = document.querySelector('#article-import-button');
    const feedback = document.querySelector('#article-import-error');
    const maxBytes = Number(importForm.dataset.maxBytes);

    function showError(message) {
      feedback.textContent = message;
      feedback.hidden = false;
      button.disabled = false;
    }

    button.addEventListener('click', () => picker.click());
    picker.addEventListener('change', async () => {
      const file = picker.files[0];
      if (!file) return;
      picker.value = '';
      feedback.hidden = true;
      button.disabled = true;
      if (file.size > maxBytes) {
        showError(`원고 크기는 ${maxBytes / 1024} KiB 이하여야 합니다.`);
        return;
      }
      try {
        importForm.elements.document.value = new TextDecoder('utf-8', { fatal: true })
          .decode(await file.arrayBuffer());
      } catch {
        showError('UTF-8 JSON 파일을 읽을 수 없습니다.');
        return;
      }
      importForm.submit();
    });
    button.disabled = false;
  }

  const form = document.querySelector('#editor');
  const container = document.querySelector('#article-fields');
  const feedback = document.querySelector('#editor-error');
  const draft = JSON.parse(document.querySelector('#article-draft').textContent);

  const text = (key, label, options = {}) => ({ key, label, ...options });
  const required = { required: true };
  const longText = { multiline: true, required: true };
  const bullets = [text('lead', '강조 문구'), text('text', '내용', longText)];
  const paragraphs = [{ ...longText, label: '문단' }];
  const sources = {
    key: 'sources', item: '출처', maximum: 6,
    fields: [text('label', '링크 이름', required), text('url', '출처 URL', { ...required, type: 'url' })],
  };
  const number = text('number', '마번', { ...required, pattern: '[1-9][0-9]?' });
  const reason = text('text', '선정 이유', longText);
  const raceTypes = JSON.parse(document.querySelector('#article-race-types').textContent);
  const groups = {
    summary: { label: '핵심 요약', item: '요약', fields: bullets, minimum: 1 },
    paragraphs: { label: '본문', item: '문단', fields: paragraphs, minimum: 1 },
    pace: {
      label: '예상 전개', item: '구간', minimum: 1,
      fields: [text('phase', '구간', required), text('text', '예상 전개', longText), sources],
    },
    variables: { label: '전개를 가를 변수', item: '변수', fields: bullets },
    picks: {
      label: '관심마', item: '관심마 분류',
      fields: [text('label', '분류명', required), {
        key: 'horses', item: '관심마', minimum: 1,
        fields: [text('number', '마번', required),
          text('text', '선정 이유', { multiline: true, allowEmpty: true })],
      }],
    },
    recommendation: {
      label: '최종 추천과 추가마',
      fields: [
        text('race_type', '경주 성격', { ...required, options: raceTypes }),
        sources,
        {
          key: 'final', item: '최종 추천마', minimum: 5, maximum: 5,
          fields: [number,
            text('role', '도전 구분', { ...required, options: ['우승 도전', '입상 도전'] }),
            text('center', '우승 후보 구분', { options: ['우승 1순위', '주요 우승 후보'] }), reason, sources],
        },
        { key: 'extras', item: '추가마·복병', maximum: 2, fields: [number, reason, sources] },
      ],
    },
    runners: {
      label: '말별 기록·조교', item: '출전마', minimum: 1,
      fields: [
        text('number', '마번', required), text('name', '마명', required),
        text('record_label', '기록 항목명', required),
        text('record', '기록 (항목 사이에 빈 줄)', {
          ...longText,
          placeholder: '한 경주의 착순·기록·구간 기록은 한 문단에 묶어 주세요.\n\n다른 경주나 주행심사, 이번 경주 관전 포인트는 빈 줄로 나눠 주세요.',
        }),
        text('highlight', '한 줄 요약'), text('training_period', '조교 기간'),
        text('training', '조교 기록', { multiline: true }),
        text('entry', '이번 출전', { multiline: true }),
      ],
    },
    model: {
      label: '연구 모델', item: '모델 수치',
      fields: [text('number', '마번', required), text('win', '우승 확률 (%)'),
        text('top_three', '3착 이내 확률 (%)')],
    },
    review: {
      label: '복기 본문', item: '복기 항목', minimum: 1,
      fields: [text('label', '항목명', required), text('title', '제목', required), {
        key: 'paragraphs', item: '문단', minimum: 1, fields: paragraphs, scalar: true,
      }],
    },
  };

  function element(tag, parent, textContent, className) {
    const node = document.createElement(tag);
    if (textContent) node.textContent = textContent;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }

  function input(parent, spec, value) {
    const label = element('label', parent, '', 'article-admin-field');
    element('span', label, spec.label);
    const tag = spec.options ? 'select' : spec.multiline ? 'textarea' : 'input';
    const node = element(tag, label);
    if (spec.options) {
      element('option', node, spec.required ? '선택해 주세요' : '선택 안 함').value = '';
      for (const option of spec.options) element('option', node, option).value = option;
      if (typeof value === 'string' && value && !spec.options.includes(value)) {
        element('option', node, value).value = value;
      }
    } else if (spec.multiline) node.rows = 3;
    else node.type = spec.type || 'text';
    node.value = typeof value === 'string' ? value : '';
    if (spec.key) node.dataset.field = spec.key;
    node.required = Boolean(spec.required);
    node.readOnly = Boolean(spec.readOnly);
    if (spec.placeholder) node.placeholder = spec.placeholder;
    if (spec.pattern) node.pattern = spec.pattern;
    if (spec.maxLength) node.maxLength = spec.maxLength;
    return node;
  }

  function readInput(node, spec, initial) {
    if (node.value === '' && initial === null) return null;
    if (node.value === initial) return initial;
    return node.value.trim() || (spec.required || spec.allowEmpty || initial === '' ? '' : undefined);
  }

  function fields(parent, specs, data) {
    const readers = specs.map(spec => {
      const initial = data?.[spec.key];
      if (spec.fields) return [spec.key, repeat(parent, spec, initial).read];
      const node = input(parent, spec, initial);
      return [spec.key, () => readInput(node, spec, initial)];
    });
    return () => Object.fromEntries(readers.map(([key, read]) => [key, read()]));
  }

  function repeat(parent, spec, initial) {
    const stack = element('div', parent, '', 'article-admin-rows');
    const add = element('button', parent, `+ ${spec.item} 추가`, 'article-admin-button');
    add.type = 'button';
    const rows = new Map();

    const minimum = spec.minimum || 0;
    const maximum = spec.maximum ?? Infinity;
    add.hidden = minimum === maximum;

    function syncButtons() {
      add.disabled = rows.size >= maximum;
      for (const row of rows.values()) row.remove.disabled = rows.size <= minimum;
    }

    function addRow(data, focus = false) {
      const row = element('fieldset', stack, '', 'article-admin-row');
      element('legend', row, minimum === maximum ? `${spec.item} ${rows.size + 1}` : spec.item);
      const inner = element('div', row, '', 'article-admin-row-fields');
      const read = spec.scalar
        ? (() => {
            const descriptor = spec.fields[0];
            const node = input(inner, descriptor, data);
            return () => readInput(node, descriptor, data);
          })()
        : fields(inner, spec.fields, data);
      const remove = element('button', row, '삭제', 'article-admin-remove');
      remove.type = 'button';
      remove.setAttribute('aria-label', `${spec.item} 삭제`);
      const meta = spec.showRaceCard ? element('p', row, '', 'article-admin-muted') : null;
      if (meta) meta.hidden = true;
      rows.set(row, { read, remove, meta });
      remove.addEventListener('click', () => {
        rows.delete(row);
        row.remove();
        syncButtons();
        add.focus();
      });
      syncButtons();
      if (focus) inner.querySelector('input, textarea, select')?.focus();
    }

    if (Array.isArray(initial)) initial.forEach(data => addRow(data));
    while (rows.size < minimum) addRow();
    add.addEventListener('click', () => {
      if (rows.size < maximum) addRow(undefined, true);
    });
    return {
      rows, addRow,
      read: () => rows.size ? [...rows.values()].map(row => row.read()) : (initial === null ? null : undefined),
    };
  }

  function section(label, open = false) {
    const panel = element('details', container, '', 'article-admin-section');
    panel.open = open;
    element('summary', panel, label);
    return { panel, body: element('div', panel, '', 'article-admin-section-body') };
  }

  const editing = container.dataset.editing === 'true';
  const basic = section('기본 정보', true).body;
  const typeLabel = element('label', basic, '', 'article-admin-field');
  element('span', typeLabel, '글 유형');
  const type = element('select', typeLabel);
  for (const [value, label] of [['preview', '경주 사전 분석'], ['review', '경주 복기']]) {
    element('option', type, label).value = value;
  }
  type.value = draft.review?.length ? 'review' : 'preview';
  type.disabled = editing;
  const pickFormatLabel = element('label', basic, '', 'article-admin-field');
  element('span', pickFormatLabel, '추천 형식');
  const pickFormat = element('select', pickFormatLabel);
  element('option', pickFormat, '최종 5두와 추가마·복병').value = 'recommendation';
  element('option', pickFormat, '기존 관심마 형식').value = 'legacy';
  pickFormat.value = draft.recommendation || !draft.slug ? 'recommendation' : 'legacy';

  const slug = input(basic, text('slug', '공개 주소', {
    maxLength: 120, pattern: '[a-z0-9]+(?:-[a-z0-9]+)*', readOnly: editing,
    placeholder: '2026-12-04-busan-1r',
  }), draft.slug);
  const baseFields = fields(basic, [
    text('date', '경주일', { type: 'date', required: true }),
    text('date_label', '경주일 표시', { placeholder: '비워두면 경주일을 사용합니다' }),
    text('race', '경주', { placeholder: '부산 1R', required: true }),
    text('title', '글 제목', required), text('description', '글 소개', longText),
  ], draft);
  const metadata = fields(basic, [
    text('start_time', '출발 시각', { type: 'time' }), text('conditions', '경주 조건'),
  ], draft);

  const summary = repeat(section(groups.summary.label, true).body, groups.summary, draft.summary);
  const raceTypeSection = section('경주 성격', true);
  const raceTypeFields = fields(
    raceTypeSection.body, groups.recommendation.fields.slice(0, 2), draft.recommendation,
  );
  const body = section('본문', true);
  const bodyFields = fields(body.body, [text('body_title', '본문 제목', required)], {
    ...draft, body_title: draft.body_title ?? (pickFormat.value === 'recommendation' ? '경주 성격' : ''),
  });
  const bodyParagraphs = repeat(body.body, { ...groups.paragraphs, scalar: true }, draft.paragraphs);
  const phaseSection = section(groups.pace.label);
  const pace = repeat(phaseSection.body, groups.pace, draft.pace ?? (
    pickFormat.value === 'recommendation' ? ['초반', '중반', '직선'].map(phase => ({ phase })) : null
  ));
  const variableSection = section(groups.variables.label);
  const variables = repeat(variableSection.body, groups.variables, draft.variables);
  const pickSection = section(groups.picks.label);
  const picks = repeat(pickSection.body, groups.picks, draft.picks);
  const recommendationSection = section(groups.recommendation.label);
  element('p', recommendationSection.body,
    '추천 순서대로 5두를 입력해 주세요. 추가마는 1두까지이며, 주요 우승 후보를 2두 표시했다면 최대 2두입니다.');
  const recommendation = fields(
    recommendationSection.body, groups.recommendation.fields.slice(2), draft.recommendation,
  );
  const runnerSection = section(groups.runners.label);
  element('p', runnerSection.body,
    '경주일과 경주를 입력한 뒤 출마표를 불러오세요. 말 기본 정보, 기수·부중의 직전 대비 변경과 당일 공지, 마체중은 DB에서 자동으로 표시합니다.',
    'article-admin-muted');
  const loadCard = element('button', runnerSection.body, 'DB 출마표 불러오기', 'article-admin-button');
  loadCard.type = 'button';
  const cardFeedback = element('p', runnerSection.body, '', 'article-admin-muted');
  cardFeedback.setAttribute('role', 'status');
  cardFeedback.hidden = true;
  const runnerMeta = fields(runnerSection.body, [text('training_period', '조교 집계 기간')], draft);
  const runners = repeat(runnerSection.body, { ...groups.runners, showRaceCard: true }, Object.entries(draft.runners || {})
    .map(([number, data]) => ({ number, ...data })));
  const raceInputs = basic.querySelectorAll('[data-field="date"], [data-field="race"]');
  let raceCard = {};
  let cardRequest;

  function showRaceCard() {
    for (const row of runners.rows.values()) {
      const { number, name } = row.read();
      const runner = raceCard[number];
      row.meta.textContent = runner?.name === name
        ? [
            runner.profile, ...runner.race_day,
            ...(runner.previous_changes?.length ? ['직전 대비', ...runner.previous_changes] : []),
            ...(runner.notices?.length ? ['당일 공지', ...runner.notices] : []),
          ].filter(Boolean).join(' · ')
        : '';
      row.meta.hidden = !row.meta.textContent;
    }
  }

  for (const node of raceInputs) {
    node.addEventListener('input', () => {
      cardRequest?.abort();
      cardFeedback.hidden = true;
      raceCard = {};
      showRaceCard();
    });
  }
  runnerSection.body.addEventListener('input', event => {
    if (event.target.matches('[data-field="number"], [data-field="name"]')) showRaceCard();
  });

  loadCard.addEventListener('click', async () => {
    const { date, race } = baseFields();
    cardFeedback.hidden = false;
    if (!date || !race) {
      cardFeedback.textContent = '기본 정보에서 경주일과 경주를 입력해 주세요. 예: 부산 1R';
      return;
    }
    const request = new AbortController();
    cardRequest = request;
    loadCard.disabled = true;
    cardFeedback.textContent = '출마표를 불러오는 중입니다.';
    try {
      const query = new URLSearchParams({ race_date: date, race });
      const response = await fetch(`/admin/articles/race-card?${query}`, { signal: request.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (request.signal.aborted) return;
      raceCard = data;
      const used = new Set();
      const blanks = [];
      for (const [field, row] of runners.rows) {
        const { number, name } = row.read();
        if (number) used.add(number);
        else if (!name) blanks.push(field);
      }
      for (const [number, { name }] of Object.entries(raceCard)) {
        if (used.has(number)) continue;
        const blank = blanks.shift();
        if (blank) {
          blank.querySelector('[data-field="number"]').value = number;
          blank.querySelector('[data-field="name"]').value = name;
          const label = blank.querySelector('[data-field="record_label"]');
          label.value ||= '최근 기록';
        } else {
          runners.addRow({ number, name, record_label: '최근 기록' });
        }
      }
      showRaceCard();
      const count = Object.keys(raceCard).length;
      const mismatched = [...runners.rows.values()].some(row => {
        const { number, name } = row.read();
        return number && raceCard[number]?.name !== name;
      });
      cardFeedback.textContent = count
        ? `출마표 ${count}두 확인.${mismatched ? ' 기존 원고에 출마표와 다른 마번·마명이 있습니다.' : ''}`
        : '해당 경주의 출마표가 DB에 없습니다. 경주일과 경주명을 확인해 주세요.';
    } catch {
      if (!request.signal.aborted) cardFeedback.textContent = '출마표를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
    } finally {
      loadCard.disabled = false;
    }
  });

  const modelSection = section(groups.model.label);
  const modelNote = fields(modelSection.body, [text('note', '모델 설명', { multiline: true })], draft.model);
  const modelRows = repeat(modelSection.body, groups.model, draft.model?.runners);
  const reviewSection = section(groups.review.label, true);
  const review = repeat(reviewSection.body, groups.review, draft.review);
  const previewSections = [body, phaseSection, variableSection, runnerSection, modelSection];

  function toggleSection({ panel }, hidden) {
    panel.hidden = hidden;
    panel.querySelectorAll('input, textarea, select').forEach(node => { node.disabled = hidden; });
  }

  function updateSections() {
    const isReview = type.value === 'review';
    const structured = pickFormat.value === 'recommendation';
    pickFormatLabel.hidden = isReview;
    previewSections.forEach(panel => toggleSection(panel, isReview));
    toggleSection(raceTypeSection, isReview || !structured);
    toggleSection(pickSection, isReview || structured);
    toggleSection(recommendationSection, isReview || !structured);
    toggleSection(reviewSection, !isReview);
  }

  function defaultSlug({ date, race }) {
    const match = /^(서울|부산|부경|제주|영천)\s*(\d+)\s*(?:R|경주)$/i.exec(race);
    if (!match) return '';
    const venues = { 서울: 'seoul', 부산: 'busan', 부경: 'busan', 제주: 'jeju', 영천: 'yeongcheon' };
    return `${date}-${venues[match[1]]}-${Number(match[2])}r${type.value === 'review' ? '-review' : ''}`;
  }

  type.addEventListener('change', updateSections);
  pickFormat.addEventListener('change', updateSections);
  form.addEventListener('invalid', event => {
    let panel = event.target.closest('details');
    while (panel) {
      panel.open = true;
      panel = panel.parentElement.closest('details');
    }
  }, true);
  form.addEventListener('submit', event => {
    feedback.hidden = true;
    const article = { ...baseFields(), ...metadata(), slug: slug.value.trim(), summary: summary.read() };
    article.date_label ||= article.date;
    article.slug ||= defaultSlug(article);
    if (!article.slug) {
      event.preventDefault();
      feedback.textContent = '공개 주소를 입력해 주세요. 예: 2026-12-04-busan-1r';
      feedback.hidden = false;
      slug.focus();
      return;
    }
    if (type.value === 'review') {
      article.review = review.read();
    } else {
      const runnerRows = runners.read();
      if (new Set(runnerRows.map(row => row.number)).size !== runnerRows.length) {
        event.preventDefault();
        feedback.textContent = '말별 기록에 같은 마번이 두 번 있습니다.';
        feedback.hidden = false;
        runnerSection.panel.open = true;
        runnerSection.panel.scrollIntoView({ block: 'start' });
        return;
      }
      Object.assign(article, bodyFields(), runnerMeta(), {
        paragraphs: bodyParagraphs.read(), pace: pace.read(), variables: variables.read(),
        runners: Object.fromEntries(runnerRows.map(({ number, ...record }) => [number, record])),
      });
      if (pickFormat.value === 'recommendation') {
        article.recommendation = { ...raceTypeFields(), ...recommendation() };
      } else article.picks = picks.read();
      const note = modelNote().note;
      const rows = modelRows.read();
      if (note || rows?.length) article.model = { note, runners: rows || [] };
    }
    form.elements.document.value = JSON.stringify(article);
  });

  updateSections();
  document.querySelectorAll('[data-editor-action]').forEach(button => { button.disabled = false; });
})();
