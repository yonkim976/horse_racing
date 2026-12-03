(() => {
  const form = document.querySelector('#editor');
  const container = document.querySelector('#article-fields');
  const feedback = document.querySelector('#editor-error');
  const draft = JSON.parse(document.querySelector('#article-draft').textContent);

  const text = (key, label, options = {}) => ({ key, label, ...options });
  const required = { required: true };
  const longText = { multiline: true, required: true };
  const bullets = [text('lead', '강조 문구'), text('text', '내용', longText)];
  const paragraphs = [{ ...longText, label: '문단' }];
  const groups = {
    summary: { label: '핵심 요약', item: '요약', fields: bullets, minimum: 1 },
    paragraphs: { label: '본문', item: '문단', fields: paragraphs, minimum: 1 },
    pace: {
      label: '예상 전개', item: '구간', minimum: 1,
      fields: [text('phase', '구간', required), text('text', '예상 전개', longText)],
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
    const node = element(spec.multiline ? 'textarea' : 'input', label);
    if (spec.multiline) node.rows = 3;
    else node.type = spec.type || 'text';
    node.value = typeof value === 'string' ? value : '';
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
      if (spec.fields) return [spec.key, repeat(parent, spec, initial)];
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

    function syncRemoveButtons() {
      for (const row of rows.values()) row.remove.disabled = rows.size <= (spec.minimum || 0);
    }

    function addRow(data, focus = false) {
      const row = element('fieldset', stack, '', 'article-admin-row');
      element('legend', row, spec.item);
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
      rows.set(row, { read, remove });
      remove.addEventListener('click', () => {
        rows.delete(row);
        row.remove();
        syncRemoveButtons();
        add.focus();
      });
      syncRemoveButtons();
      if (focus) inner.querySelector('input, textarea')?.focus();
    }

    if (Array.isArray(initial)) initial.forEach(data => addRow(data));
    if (!rows.size && spec.minimum) addRow();
    add.addEventListener('click', () => addRow(undefined, true));
    return () => rows.size ? [...rows.values()].map(row => row.read()) : (initial === null ? null : undefined);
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
  const body = section('본문', true);
  const bodyFields = fields(body.body, [text('body_title', '본문 제목', required)], draft);
  const bodyParagraphs = repeat(body.body, { ...groups.paragraphs, scalar: true }, draft.paragraphs);
  const phaseSection = section(groups.pace.label);
  const pace = repeat(phaseSection.body, groups.pace, draft.pace);
  const variableSection = section(groups.variables.label);
  const variables = repeat(variableSection.body, groups.variables, draft.variables);
  const pickSection = section(groups.picks.label);
  const picks = repeat(pickSection.body, groups.picks, draft.picks);
  const runnerSection = section(groups.runners.label);
  const runnerMeta = fields(runnerSection.body, [text('training_period', '조교 집계 기간')], draft);
  const runners = repeat(runnerSection.body, groups.runners, Object.entries(draft.runners || {})
    .map(([number, data]) => ({ number, ...data })));

  const modelSection = section(groups.model.label);
  const modelNote = fields(modelSection.body, [text('note', '모델 설명', { multiline: true })], draft.model);
  const modelRows = repeat(modelSection.body, groups.model, draft.model?.runners);
  const reviewSection = section(groups.review.label, true);
  const review = repeat(reviewSection.body, groups.review, draft.review);
  const previewSections = [body, phaseSection, variableSection, pickSection, runnerSection, modelSection];

  function updateSections() {
    previewSections.forEach(({ panel }) => {
      panel.hidden = type.value === 'review';
      panel.querySelectorAll('input, textarea').forEach(node => { node.disabled = panel.hidden; });
    });
    reviewSection.panel.hidden = type.value !== 'review';
    reviewSection.panel.querySelectorAll('input, textarea').forEach(node => {
      node.disabled = reviewSection.panel.hidden;
    });
  }

  function defaultSlug({ date, race }) {
    const match = /^(서울|부산|부경|제주|영천)\s*(\d+)\s*(?:R|경주)$/i.exec(race);
    if (!match) return '';
    const venues = { 서울: 'seoul', 부산: 'busan', 부경: 'busan', 제주: 'jeju', 영천: 'yeongcheon' };
    return `${date}-${venues[match[1]]}-${Number(match[2])}r${type.value === 'review' ? '-review' : ''}`;
  }

  type.addEventListener('change', updateSections);
  form.addEventListener('invalid', event => {
    let panel = event.target.closest('details');
    while (panel) {
      panel.open = true;
      panel = panel.parentElement.closest('details');
    }
  }, true);
  form.addEventListener('submit', event => {
    feedback.hidden = true;
    const article = { ...baseFields(), ...metadata(), slug: slug.value.trim(), summary: summary() };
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
      article.review = review();
    } else {
      const runnerRows = runners();
      if (new Set(runnerRows.map(row => row.number)).size !== runnerRows.length) {
        event.preventDefault();
        feedback.textContent = '말별 기록에 같은 마번이 두 번 있습니다.';
        feedback.hidden = false;
        runnerSection.panel.open = true;
        runnerSection.panel.scrollIntoView({ block: 'start' });
        return;
      }
      Object.assign(article, bodyFields(), runnerMeta(), {
        paragraphs: bodyParagraphs(), pace: pace(), variables: variables(), picks: picks(),
        runners: Object.fromEntries(runnerRows.map(({ number, ...record }) => [number, record])),
      });
      const note = modelNote().note;
      const rows = modelRows();
      if (note || rows?.length) article.model = { note, runners: rows || [] };
    }
    form.elements.document.value = JSON.stringify(article);
  });

  updateSections();
  document.querySelectorAll('[data-editor-action]').forEach(button => { button.disabled = false; });
})();
