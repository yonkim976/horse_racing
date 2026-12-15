const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../src/horse_racing/web/static/js/home-follow.js"), "utf8");
const channel = "https://www.youtube.com/channel/UCfqTvLflbPMjGtOhljrM9XA";
const android = "Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36";

function click(href, userAgent, modifiers = {}) {
  const dashboard = { contains: () => true, dataset: {} };
  const clicks = [];
  let destination;
  const event = {
    target: { closest: selector => selector === "a[href]" ? { href } : null },
    button: 0,
    preventDefault() { this.defaultPrevented = true; },
    ...modifiers,
  };
  vm.runInNewContext(source, {
    navigator: { userAgent },
    document: {
      hidden: true,
      querySelector: () => dashboard,
      addEventListener(type, handler) { if (type === "click") clicks.push(handler); },
    },
    location: { hash: "", assign(url) { destination = url; } },
    window: { addEventListener() {} },
    clearTimeout,
  });
  for (const listener of clicks) listener(event);
  return { destination, prevented: !!event.defaultPrevented };
}

test("Android Chrome offers the YouTube app and preserves the full web fallback", () => {
  for (const href of [channel, "https://youtu.be/fvSlb1mKl8c", "https://youtu.be/CIOuNpIzCME?t=378"]) {
    const result = click(href, android);
    assert.equal(result.prevented, true);
    assert.equal(result.destination, href.replace("https:", "intent:") +
      "#Intent;scheme=https;package=com.google.android.youtube;S.browser_fallback_url=" +
      encodeURIComponent(href) + ";end");
  }
});

test("native links stay intact on desktop, iOS, modified clicks and unrelated URLs", () => {
  for (const result of [
    click(channel, "Mozilla/5.0 (Macintosh) Chrome/130.0"),
    click(channel, "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15"),
    click(channel, android, { ctrlKey: true }),
    click("https://mapilog.xyz/guide", android),
    click("https://youtu.be.example.org/fvSlb1mKl8c", android),
    click(channel + "#unsafe", android),
  ]) assert.deepEqual(result, { destination: undefined, prevented: false });
});
