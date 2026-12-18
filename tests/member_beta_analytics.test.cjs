const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../src/horse_racing/web/static/js/analytics-consent.js"), "utf8");
const slug = "2026-12-18-busan-8r";
const referral = "mapilog_referral_landing";
const events = [
  { event: referral, article_slug: slug, source: "youtube" },
  { event: "mapilog_deep_analysis_click", article_slug: slug },
  { event: "mapilog_member_sign_up", article_slug: slug },
  { event: "mapilog_member_analysis_view", article_slug: slug },
  { event: "mapilog_next_race_click", article_slug: slug },
];
const consentAgeLimit = 180 * 86_400_000;
const now = Date.UTC(2026, 11, 18);
const allowed = { collection: true, transfer: true, saved: now };

function interactiveElement() {
  const listeners = new Map();
  return {
    hidden: true,
    addEventListener(type, listener) { listeners.set(type, listener); },
    dispatch(type) { listeners.get(type)?.(); },
  };
}

function loadAnalytics(choice, hostname = "mapilog.xyz", dataset = {
  container: "GTM-TEST", measurement: "G-TEST",
}, route = {}) {
  let currentTime = now;
  const listeners = new Map();
  const appendedScripts = [];
  const writes = [];
  const controls = new Map();
  const footer = interactiveElement();
  const notice = { ...interactiveElement(), querySelector: interactiveElement };
  const dialog = {
    ...interactiveElement(),
    open: false,
    showModal() { this.open = true; },
    close() { this.open = false; this.dispatch("close"); },
    querySelector(selector) {
      if (!controls.has(selector)) controls.set(selector, interactiveElement());
      return controls.get(selector);
    },
  };
  const window = {
    addEventListener(type, listener) { listeners.set(type, listener); },
  };

  vm.runInNewContext(script, {
    window,
    document: {
      currentScript: { dataset },
      querySelector: selector => selector === ".stats-notice" ? notice : null,
      querySelectorAll: selector => selector === "[data-stats-open]" ? [footer] : [],
      getElementById: () => dialog,
      createElement: () => ({}),
      head: { appendChild: element => appendedScripts.push(element) },
      cookie: "",
    },
    localStorage: {
      getItem: () => choice ? JSON.stringify(choice) : null,
      setItem(key, value) { writes.push({ key, value }); },
    },
    location: { hostname, ...route },
    Date: { now: () => currentTime },
    clearTimeout() {},
    setTimeout() {},
  });

  return {
    appendedScripts,
    writes,
    footer,
    notice,
    dialog,
    advanceTime(ms) { currentTime += ms; },
    emit(detail) { listeners.get("mapilog:beta-analytics")({ detail }); },
    entries() {
      return Array.from(window.dataLayer ?? [])
        .filter(entry => entry.event && entry.event !== "gtm.js")
        .map(entry => ({ ...entry }));
    },
  };
}

test("login skips the first notice and keeps manual settings without enabling analytics", () => {
  const analytics = loadAnalytics(null, "mapilog.xyz", { suppressNotice: "" });
  const { notice, footer, dialog, writes, appendedScripts } = analytics;
  assert.equal(notice.hidden, true);
  assert.equal(footer.hidden, false);
  assert.deepEqual(writes, []);

  footer.dispatch("click");
  assert.equal(dialog.open, true);
  assert.equal(dialog.querySelector('[name="analytics-collection"]').checked, false);
  assert.equal(dialog.querySelector('[name="analytics-transfer"]').checked, false);
  dialog.querySelector("[data-stats-close]").dispatch("click");
  assert.equal(dialog.open, false);
  assert.equal(notice.hidden, true);
  assert.deepEqual(writes, []);

  footer.dispatch("click");
  dialog.querySelector('[name="analytics-collection"]').checked = true;
  dialog.querySelector('[name="analytics-transfer"]').checked = true;
  dialog.querySelector("[data-stats-save]").dispatch("click");
  assert.equal(writes.length, 1);
  assert.deepEqual(JSON.parse(writes[0].value), allowed);
  assert.equal(notice.hidden, true);
  assert.deepEqual(appendedScripts, []);
  assert.deepEqual(loadAnalytics(allowed, "mapilog.xyz", { suppressNotice: "" }).appendedScripts, []);
});

test("public pages offer first-time settings again after the dialog is dismissed", () => {
  const { notice, footer, dialog, writes, appendedScripts } = loadAnalytics(null);
  assert.equal(notice.hidden, false);
  footer.dispatch("click");
  assert.equal(notice.hidden, true);
  dialog.querySelector("[data-stats-close]").dispatch("click");
  assert.equal(notice.hidden, false);
  assert.deepEqual(writes, []);
  assert.deepEqual(appendedScripts, []);
});

test("all five member beta events reach the data layer with both consents", () => {
  const analytics = loadAnalytics(allowed);
  const geombit = { ...events[0], source: "geombit" };
  [...events, geombit].forEach(analytics.emit);
  assert.equal(analytics.appendedScripts.length, 1);
  assert.deepEqual(analytics.entries(), [...events, geombit]);
});

test("missing, partial, declined, expired, and localhost consent block member events", () => {
  for (const [label, choice, hostname] of [
    ["missing", null],
    ["collection only", { ...allowed, transfer: false }],
    ["transfer only", { ...allowed, collection: false }],
    ["declined", { ...allowed, collection: false, transfer: false }],
    ["expired", { ...allowed, saved: now - consentAgeLimit }],
    ["localhost", allowed, "localhost"],
  ]) {
    const analytics = loadAnalytics(choice, hostname);
    events.forEach(analytics.emit);
    assert.equal(analytics.appendedScripts.length, 0, label);
    assert.deepEqual(analytics.entries(), [], label);
  }
});

test("member events stop when consent expires after the container loads", () => {
  const analytics = loadAnalytics(allowed);
  analytics.advanceTime(consentAgeLimit);
  events.forEach(analytics.emit);
  assert.equal(analytics.appendedScripts.length, 1);
  assert.deepEqual(analytics.entries(), []);
});

test("extra PII is stripped and contaminated slugs and referral sources are rejected", () => {
  const analytics = loadAnalytics(allowed);
  for (const entry of events) {
    analytics.emit({ source: "example@example.test", ...entry, email: "example@example.test", phone: "010-1234-5678" });
    analytics.emit({ ...entry, article_slug: `${slug}?email=example@example.test` });
    analytics.emit({ ...entry, article_slug: `${slug}/010-1234-5678` });
    analytics.emit({ ...entry, article_slug: [slug] });
    analytics.emit({ ...entry, article_slug: { toString: () => slug, email: "example@example.test" } });
  }
  analytics.emit({ ...events[0], source: "youtube?email=example@example.test" });
  analytics.emit({ ...events[0], source: "010-1234-5678" });
  assert.deepEqual(analytics.entries(), events);
});


test("membership notices leave the policy readable and optional analytics off", () => {
  for (const route of [{ pathname: "/terms" }, { pathname: "/privacy", hash: "#member-policy" }]) {
    const page = loadAnalytics(null, "mapilog.xyz", undefined, route);
    assert.equal(page.notice.hidden, true);
    assert.deepEqual(page.appendedScripts, []);
    page.footer.dispatch("click");
    assert.equal(page.dialog.open, true);
    assert.deepEqual(page.writes, []);
  }
});
