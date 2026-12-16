const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../src/horse_racing/web/static/js/analysis-navigation.js"), "utf8");

test("throttled analysis navigation keeps the current page and offers a manual retry", async () => {
  const handlers = {};
  const noop = () => {};
  const root = {
    dataset: {}, toggleAttribute: noop, setAttribute: noop, removeAttribute: noop,
    querySelector: () => null, querySelectorAll: () => [],
  };
  let status;
  let requests = 0;
  const href = "https://benchmark.invalid/analysis?race_id=1";
  const document = {
    documentElement: { dataset: { layout: "desktop" } },
    body: { append(element) { status = element; } },
    querySelector: () => root,
    createElement: () => ({
      setAttribute: noop, addEventListener: noop,
      replaceChildren(text) { this.message = text; },
      append(button) { this.retry = button.textContent; },
    }),
    createTextNode: text => text,
    addEventListener: (name, handler) => { handlers[name] = handler; },
  };
  runInNewContext(source, {
    document, window: { addEventListener: noop }, history: {},
    location: new URL(href), URL, AbortController, setTimeout, clearTimeout, performance,
    fetch: async () => {
      requests += 1;
      return new Response("", { status: 429, headers: { "Retry-After": "2" } });
    },
  });
  handlers["analysis:navigate"]({ detail: { href: "/analysis?race_id=2" }, preventDefault: noop });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests, 1);
  assert.equal(status.hidden, false);
  assert.match(status.message, /2초 후/);
  assert.equal(status.retry, "다시 시도");
});
