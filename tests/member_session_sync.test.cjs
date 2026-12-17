const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

const scripts = "../src/horse_racing/web/static/js/";
const origin = "https://mapilog.example";
const slug = "2026-12-18-busan-8r";
const otherSlug = "2026-12-18-busan-9r";
const articlePath = `/articles/${slug}`;
const returnPath = `${articlePath}#member-analysis`;
const privateAnalysis = "PRIVATE MEMBER ANALYSIS";

class EventSurface {
  listeners = new Map();

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  dispatchEvent(event) {
    for (const listener of this.listeners.get(event.type) ?? []) listener(event);
    this[`on${event.type}`]?.(event);
    return !event.defaultPrevented;
  }
}

function openBrowser(useBroadcastChannel) {
  const windows = new Set();
  const channels = new Set();
  const localValues = new Map();
  const messages = [];
  const deliveries = [];

  function openPage(path, { session = new Map(), article, standalone, fetch, redirectCount = 0 } = {}) {
    const window = new EventSurface();
    const document = new EventSurface();
    const location = new URL(path, origin);
    const sessionStorage = {
      getItem: key => session.get(key) ?? null,
      setItem: (key, value) => session.set(key, String(value)),
      removeItem: key => session.delete(key),
    };
    const localStorage = {
      getItem: key => localValues.get(key) ?? null,
      setItem(key, value) {
        value = String(value);
        const oldValue = this.getItem(key);
        if (oldValue === value) return;
        localValues.set(key, value);
        messages.push({ transport: "storage", key, value });
        for (const peer of windows) {
          if (peer === window) continue;
          deliveries.push(() => peer.dispatchEvent({
            type: "storage", key, oldValue, newValue: value, storageArea: peer.localStorage,
          }));
        }
      },
      removeItem(key) {
        const oldValue = this.getItem(key);
        if (oldValue === null) return;
        localValues.delete(key);
        for (const peer of windows) {
          if (peer === window) continue;
          deliveries.push(() => peer.dispatchEvent({
            type: "storage", key, oldValue, newValue: null, storageArea: peer.localStorage,
          }));
        }
      },
    };

    class BroadcastChannel extends EventSurface {
      constructor(name) {
        super();
        this.name = name;
        this.window = window;
        channels.add(this);
      }

      postMessage(data) {
        messages.push({ transport: "broadcast", key: this.name, value: structuredClone(data) });
        for (const channel of channels) {
          if (channel === this || channel.name !== this.name) continue;
          deliveries.push(() => channel.dispatchEvent({ type: "message", data: structuredClone(data) }));
        }
      }

      close() { channels.delete(this); }
    }

    Object.assign(document, {
      hidden: false,
      referrer: "",
      querySelector: selector => ({
        "[data-beta-article]": article,
        "body > [data-member-state='member']": standalone,
      })[selector] ?? null,
    });
    const globals = {
      window, document, location, sessionStorage, localStorage, fetch,
      AbortController, DOMParser, Event, URL, URLSearchParams,
      performance: { getEntriesByType: () => [{ redirectCount }] },
    };
    if (useBroadcastChannel) globals.BroadcastChannel = BroadcastChannel;
    Object.assign(window, globals);
    windows.add(window);

    const context = vm.createContext(globals);
    function run(name) {
      const filename = require.resolve(scripts + name);
      vm.runInContext(fs.readFileSync(filename, "utf8"), context, { filename });
    }
    run("member-session.js");
    if (article) run("member-beta.js");
    return {
      document,
      location,
      session,
      navigate(nextPath, redirectCount = 0) {
        windows.delete(window);
        for (const channel of channels) {
          if (channel.window === window) channel.close();
        }
        return openPage(nextPath, { session, redirectCount });
      },
    };
  }

  return {
    openPage,
    messages,
    deliverMessages() {
      let delivered = 0;
      while (deliveries.length) {
        assert.ok(++delivered <= 10, "session notifications must not bounce between tabs");
        deliveries.shift()();
      }
    },
  };
}

function submitLogout(page) {
  const form = {
    matches: selector => selector === "form[data-member-session-end]",
  };
  const event = new Event("submit", { cancelable: true });
  Object.defineProperty(event, "target", { value: form });
  const nativeSubmit = page.document.dispatchEvent(event);
  assert.ok(nativeSubmit, "the logout form still submits with native navigation");
}

function openArticle(browser, articleSlug = slug) {
  const body = {
    firstElementChild: null,
    replaceChildren() { this.firstElementChild = null; },
    append(fragment) { this.firstElementChild = fragment; },
    setAttribute() {},
    removeAttribute() {},
  };
  const fallback = { querySelector: () => ({ removeAttribute() {} }) };
  const status = { classList: { add() {}, remove() {} } };
  const panel = {
    dataset: { memberEndpoint: `/member/articles/${articleSlug}` },
    style: { removeProperty() {} },
    getBoundingClientRect: () => ({ height: 100 }),
    querySelector: selector => ({
      "[data-member-body]": body,
      "[data-member-fallback]": fallback,
      "[data-member-status]": status,
      h2: { focus() {} },
    })[selector],
  };
  const article = new EventSurface();
  article.dataset = { betaArticle: articleSlug };
  article.querySelector = selector => selector === "[data-member-endpoint]" ? panel : null;
  article.querySelectorAll = () => [];
  const requests = [];
  const page = browser.openPage(`/articles/${articleSlug}`, {
    article,
    fetch(url, options) {
      return new Promise(resolve => {
        requests.push({
          url,
          options,
          respond(state) {
            resolve({
              status: state === "member" ? 200 : 401,
              headers: new Map([["content-type", "text/html; charset=utf-8"]]),
              text: async () => state,
            });
          },
        });
      });
    },
  });
  return { ...page, body, requests };
}

class DOMParser {
  parseFromString(state) {
    return {
      body: {
        firstElementChild: {
          dataset: { memberState: state },
          textContent: state === "member" ? privateAnalysis : "로그인 안내",
          hasAttribute: name => name === "data-member-state",
        },
      },
    };
  }
}

const finishRequests = () => new Promise(resolve => setImmediate(resolve));

for (const useBroadcastChannel of [true, false]) {
  const transport = useBroadcastChannel ? "broadcast" : "storage";
  const key = useBroadcastChannel ? "mapilog:member-session" : "mapilog:member-session-ended";
  test(`logout clears another visible tab and revalidates through ${transport}`, async () => {
    const browser = openBrowser(useBroadcastChannel);
    const account = browser.openPage(`/member/account?slug=${slug}`);
    const reader = openArticle(browser);
    const pendingReader = openArticle(browser, otherSlug);
    reader.requests[0].respond("member");
    await finishRequests();
    assert.equal(reader.body.firstElementChild.textContent, privateAnalysis);

    submitLogout(account);
    browser.deliverMessages();
    assert.equal(reader.body.firstElementChild.textContent, privateAnalysis);
    assert.deepEqual(browser.messages, []);

    assert.match(account.session.get("mapilog:member-session-return"), /^\d+$/);

    account.navigate(returnPath, 1);
    browser.deliverMessages();
    assert.equal(reader.body.firstElementChild, null);
    assert.equal(reader.requests[0].options.signal.aborted, true);
    assert.equal(pendingReader.requests[0].options.signal.aborted, true);
    assert.equal(reader.requests.length, 2);
    assert.equal(pendingReader.requests.length, 2);
    assert.equal(reader.requests[1].url, `/member/articles/${slug}`);
    assert.equal(reader.requests[1].options.cache, "no-store");
    assert.equal(reader.requests[1].options.credentials, "same-origin");

    pendingReader.requests[0].respond("member");
    await finishRequests();
    assert.equal(pendingReader.body.firstElementChild, null);
    reader.requests[1].respond("guest");
    pendingReader.requests[1].respond("guest");
    await finishRequests();
    assert.equal(reader.body.firstElementChild.dataset.memberState, "guest");
    assert.equal(pendingReader.body.firstElementChild.dataset.memberState, "guest");

    browser.deliverMessages();
    assert.deepEqual(browser.messages, [{ transport, key, value: "ended" }]);
    assert.equal(account.session.size, 0);
  });
}

test("an unsuccessful logout does not clear another tab or broadcast a session change", async () => {
  const browser = openBrowser(true);
  const account = browser.openPage(`/member/account?slug=${slug}`);
  const reader = openArticle(browser);
  reader.requests[0].respond("member");
  await finishRequests();

  submitLogout(account);
  const error = account.navigate("/member/logout");
  browser.deliverMessages();
  assert.equal(reader.body.firstElementChild.textContent, privateAnalysis);
  assert.deepEqual(browser.messages, []);
  assert.equal(error.session.size, 0);

  error.navigate(returnPath, 1);
  browser.deliverMessages();
  assert.equal(reader.body.firstElementChild.textContent, privateAnalysis);
  assert.deepEqual(browser.messages, []);
});

test("logout removes standalone member content before reloading the document", () => {
  const browser = openBrowser(true);
  const account = browser.openPage("/member/account");
  const actions = [];
  const reader = browser.openPage(`/member/articles/${slug}`, {
    standalone: { remove: () => actions.push("remove") },
  });
  reader.location.reload = () => actions.push("reload");

  submitLogout(account);
  account.navigate("/articles", 1);
  browser.deliverMessages();
  assert.deepEqual(actions, ["remove", "reload"]);
});
