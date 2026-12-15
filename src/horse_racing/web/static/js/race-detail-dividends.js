(() => {
  const dataNode = document.getElementById("dividend-board-data");
  const board = document.getElementById("dividend-board");
  if (!dataNode || !board) return;
  const data = JSON.parse(dataNode.textContent);
  const title = board.querySelector("#dividend-board-title");
  const note = board.querySelector("[data-dividend-note]");
  const caption = board.querySelector("[data-dividend-caption]");
  const axisBox = board.querySelector("[data-dividend-axis]");
  const body = board.querySelector("[data-dividend-body]");
  const cards = [...document.querySelectorAll("[data-dividend-pool]")];
  let axis = null;

  const oddsText = (value) => value.replace(/배$/, "");
  const cell = (text, className) => {
    const node = document.createElement("td");
    node.textContent = text ? oddsText(text) : "—";
    if (!text) node.classList.add("is-empty");
    if (className) node.classList.add(className);
    return node;
  };
  const head = (text) => {
    const node = document.createElement("th");
    node.textContent = text;
    node.scope = "col";
    return node;
  };
  const rowHead = (text) => {
    const node = document.createElement("th");
    node.textContent = text;
    node.scope = "row";
    return node;
  };
  const quote = (pool, key) => pool.quotes[key] || "";
  const hit = (pool, key) => pool.winners.includes(key);

  const renderList = (pool) => {
    const list = document.createElement("div");
    list.className = "dividend-list";
    data.numbers.forEach((number) => {
      const key = String(number);
      const row = document.createElement("div");
      row.className = "dividend-list-row";
      if (hit(pool, key)) row.classList.add("is-hit");
      const silk = document.createElement("span");
      silk.className = `silk-number silk-${number}`;
      silk.textContent = key;
      const odds = document.createElement("strong");
      const value = quote(pool, key);
      odds.textContent = value ? oddsText(value) : "—";
      if (!value) odds.classList.add("is-empty");
      row.append(silk, odds);
      list.append(row);
    });
    return list;
  };

  const renderGrid = (pool, mode) => {
    const numbers = mode === "triangle" || mode === "square"
      ? data.numbers
      : data.numbers.filter((number) => number !== axis);
    const columns = mode === "triangle" ? numbers.slice(0, -1) : numbers;
    const rows = mode === "triangle" ? numbers.slice(1) : numbers;
    const table = document.createElement("table");
    table.className = "dividend-board-table";
    const thead = document.createElement("thead");
    const header = document.createElement("tr");
    header.append(head("마번"));
    columns.forEach((number) => header.append(head(String(number))));
    thead.append(header);
    const tbody = document.createElement("tbody");
    rows.forEach((rowNumber) => {
      const row = document.createElement("tr");
      row.append(rowHead(String(rowNumber)));
      columns.forEach((columnNumber) => {
        const shown = mode === "triangle" ? rowNumber > columnNumber : rowNumber !== columnNumber;
        if (!shown) {
          row.append(cell(""));
          return;
        }
        const pair = [rowNumber, columnNumber].sort((left, right) => left - right);
        const key = mode === "square"
          ? `${rowNumber}-${columnNumber}`
          : mode === "trifecta"
            ? `${axis}-${rowNumber}-${columnNumber}`
            : mode === "trio"
              ? [axis, ...pair].sort((left, right) => left - right).join("-")
              : pair.join("-");
        row.append(cell(quote(pool, key), hit(pool, key) ? "is-hit" : ""));
      });
      tbody.append(row);
    });
    table.append(thead, tbody);
    return table;
  };

  const renderAxis = (pool) => {
    const usesAxis = pool.kind === "trio" || pool.kind === "trifecta";
    axisBox.hidden = !usesAxis;
    axisBox.replaceChildren();
    if (!usesAxis) return;
    const label = document.createElement("span");
    label.textContent = pool.kind === "trifecta" ? "1착 마번" : "기준 마번";
    axisBox.append(label);
    data.numbers.forEach((number) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `silk-number silk-${number}`;
      button.textContent = String(number);
      button.setAttribute("aria-label", `${number}번`);
      button.setAttribute("aria-pressed", number === axis ? "true" : "false");
      button.addEventListener("click", () => {
        if (number === axis) return;
        axis = number;
        axisBox.querySelectorAll("button").forEach(control => {
          control.setAttribute("aria-pressed", String(control === button));
        });
        body.replaceChildren(renderGrid(pool, pool.kind));
      });
      axisBox.append(button);
    });
  };

  const render = (pool) => {
    const captions = {
      triangle: "세로와 가로 마번이 만나는 칸입니다.",
      square: "세로는 1착, 가로는 2착입니다.",
      trio: "고른 기준 마번과 나머지 두 마번의 조합입니다.",
      trifecta: "세로는 2착, 가로는 3착입니다.",
    };
    title.textContent = pool.label;
    note.textContent = pool.partial
      ? "저장된 조합만 표시합니다. 색으로 표시된 칸이 적중입니다."
      : "색으로 표시된 칸이 적중 조합입니다.";
    caption.hidden = pool.kind === "list";
    caption.textContent = captions[pool.kind] || "";
    board.classList.toggle("is-list", pool.kind === "list");
    renderAxis(pool);
    body.replaceChildren(pool.kind === "list" ? renderList(pool) : renderGrid(pool, pool.kind));
  };

  const show = (betType) => {
    const pool = data.pools[betType];
    if (!pool) return;
    axis = pool.axis || data.numbers[0] || null;
    cards.forEach((card) => {
      card.setAttribute("aria-expanded", card.dataset.dividendPool === betType ? "true" : "false");
    });
    render(pool);
    if (!board.open) board.showModal();
  };

  cards.forEach((card) => {
    const open = () => show(card.dataset.dividendPool);
    card.addEventListener("click", open);
    card.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      open();
    });
  });
  board.querySelector("[data-dividend-close]").addEventListener("click", () => board.close());
  board.addEventListener("click", (event) => {
    if (event.target !== board) return;
    const box = board.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) {
      board.close();
    }
  });
  board.addEventListener("close", () => {
    cards.forEach((card) => card.setAttribute("aria-expanded", "false"));
  });
})();
