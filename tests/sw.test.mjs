/* Checks site/sw.js, the copy for weak signal: fresh data always wins, the copy is used only when the network fails or is slow.

   Run: node --test tests/            (tests/test_page.py runs it too, together with the Python tests) */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import vm from "node:vm";

const CODE = readFileSync(new URL("../site/sw.js", import.meta.url), "utf8");
const BASE = "https://example.test/ALECO/";
let network, store, listeners, clock;

/** A made-up browser: one cache, a network we control and a clock that jumps instead of waiting. */
function start() {
  store = new Map(); listeners = {}; clock = 0; network = {};
  const key = (r) => (typeof r === "string" ? new URL(r, BASE).href : r.url);
  const cache = {
    match: async (r) => store.get(key(r))?.clone(), put: async (r, answer) => void store.set(key(r), answer),
    keys: async () => [...store.keys()].map((url) => ({ url })), delete: async (r) => store.delete(key(r)),
  };
  const context = {
    URL, Response, Promise, Date: { now: () => clock }, console,
    setTimeout: (fn, ms) => { const timer = { on: true }; setImmediate(() => setImmediate(() => { if (timer.on) { clock += ms; fn(); } })); return timer; },
    clearTimeout: (timer) => { if (timer) timer.on = false; },
    caches: { open: async () => cache, keys: async () => ["aleco-1"], delete: async () => true },
    fetch: async (r) => { const answer = network[key(r)]; if (answer === "never") return new Promise(() => {}); if (!answer) throw new TypeError("no network"); return new Response(answer.body ?? answer, { status: answer.status ?? 200 }); },
  };
  context.self = { addEventListener: (type, fn) => { listeners[type] = fn; }, skipWaiting: () => {}, clients: { claim: async () => {} }, registration: { scope: BASE }, location: new URL("sw.js", BASE) };
  vm.runInNewContext(CODE, context);
}

/** What the page gets for an address: the text, null when the worker leaves the request alone, "error" when it fails. */
async function get(address, options = {}) {
  let answer = null;
  const waiting = [];
  listeners.fetch({ request: { url: new URL(address, BASE).href, method: "GET", mode: "cors", ...options }, respondWith: (x) => { answer = x; }, waitUntil: (x) => waiting.push(x) });
  if (!answer) return null;
  try { const r = await answer; const text = await r.text(); await Promise.all(waiting); return text; } catch { return "error"; }
}

/** The page tells the worker which files it uses. */
async function keep(...addresses) {
  const waiting = [];
  listeners.message({ data: { keep: addresses.map((a) => new URL(a, BASE).href) }, waitUntil: (x) => waiting.push(x) });
  await Promise.all(waiting);
}

beforeEach(start);

test("fresh data wins over the copy", async () => {
  network[`${BASE}data/places.geojson`] = "old";
  await get("data/places.geojson");
  network[`${BASE}data/places.geojson`] = "new";
  assert.equal(await get("data/places.geojson"), "new");
});
test("without signal the copy opens", async () => {
  network[`${BASE}data/places.geojson`] = "list";
  await get("data/places.geojson");
  network = {};
  assert.equal(await get("data/places.geojson"), "list");
});
test("when the network does not answer in time, the copy opens", async () => {
  network[`${BASE}data/places.geojson`] = "list";
  await get("data/places.geojson");
  network[`${BASE}data/places.geojson`] = "never";
  assert.equal(await get("data/places.geojson"), "list");
  assert.ok(clock <= 5000, `waited ${clock} ms`);
});
test("after one slow answer the next files come from the copy at once", async () => {
  for (const f of ["app.js?v=1", "style.css?v=1"]) { network[BASE + f] = f; await get(f); network[BASE + f] = "never"; }
  await get("app.js?v=1");
  const waited = clock;
  assert.equal(await get("style.css?v=1"), "style.css?v=1");
  assert.equal(clock, waited);
});
test("a shared link opens the page without signal too", async () => {
  network[BASE] = "page";
  await get("", { mode: "navigate" });
  network = {};
  assert.equal(await get("?kde=Pezinok&co=syr", { mode: "navigate" }), "page");
});
test("a page that was never opened is not replaced by another one", async () => {
  network[BASE] = "page";
  await get("", { mode: "navigate" });
  network = {};
  assert.equal(await get("okres/pezinok/", { mode: "navigate" }), "error");
});
test("an error page never replaces the copy", async () => {
  network[`${BASE}data/places.geojson`] = "list";
  await get("data/places.geojson");
  network[`${BASE}data/places.geojson`] = { status: 503, body: "busy" };
  await get("data/places.geojson");
  network = {};
  assert.equal(await get("data/places.geojson"), "list");
});
test("other websites, other methods and downloads are left alone", async () => {
  assert.equal(await get("https://tiles.openfreemap.org/planet"), null);
  assert.equal(await get("https://example.test/other/"), null);
  assert.equal(await get("data/places.geojson", { method: "POST" }), null);
});
test("the first visit is kept as well, and old versions go", async () => {
  Object.assign(network, { [BASE]: "page", [`${BASE}app.js?v=1`]: "one", [`${BASE}app.js?v=2`]: "two" });
  await keep("", "app.js?v=1");
  await keep("", "app.js?v=2");
  assert.deepEqual([...store.keys()].sort(), [BASE, `${BASE}app.js?v=2`]);
  network = {};
  assert.equal(await get("app.js?v=2"), "two");
});
