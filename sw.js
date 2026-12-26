/* Keeps a copy of the page and the list of places, so that ALECO also opens on a farm road with a weak signal.

   Fresh files always come first. The copy is used only when the network fails or does not answer within four seconds; then the
   next half minute goes straight to the copy, so nobody waits four seconds for every file. The copy stays in the visitor's
   browser: it holds only the page and the list, no number that would tell visitors apart, and nothing is sent anywhere. That is
   storage a visitor's own request needs, so it takes no consent banner (§ 109 (8) of Act 452/2021); the privacy notice explains it.
   app.js registers this file and tells it (message "keep") which files the page uses.
   To switch it off for everybody, publish a version that only does: self.registration.unregister() */
const CACHE = "aleco-1";
const PATIENCE = 4000, WEAK = 30000;  // milliseconds
let weakUntil = 0;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  for (const name of await caches.keys()) if (name !== CACHE) await caches.delete(name);
  await self.clients.claim();
})()));

/** The address a file is kept under: a page without its search, so every shared link finds the same copy. */
function keyOf(request) {
  const url = new URL(request.url);
  if (request.mode === "navigate") url.search = "";
  url.hash = "";
  return url.href;
}

/** The network's answer; good ones are kept for later. */
async function fresh(request, key, cache) {
  const answer = await fetch(request);
  if (answer.ok) await cache.put(key, answer.clone());
  return answer;
}

/** Fresh when the network is quick enough, otherwise the copy; without a copy we wait for the network. */
async function answer(request) {
  const cache = await caches.open(CACHE);
  const key = keyOf(request);
  const copy = await cache.match(key);
  const network = fresh(request, key, cache);
  if (!copy) return network;
  network.catch(() => {});  // it may still fail after we have answered with the copy
  if (Date.now() < weakUntil) return copy;
  let timer;
  const late = new Promise((resolve) => { timer = setTimeout(() => { weakUntil = Date.now() + WEAK; resolve(copy); }, PATIENCE); });
  return Promise.race([network.catch(() => copy), late]).finally(() => clearTimeout(timer));
}

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || !e.request.url.startsWith(self.registration.scope)) return;
  e.respondWith(answer(e.request));
});

self.addEventListener("message", (e) => {
  if (!e.data?.keep) return;
  e.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    for (const url of e.data.keep) {
      if (!url.startsWith(self.registration.scope)) continue;
      if (!(await cache.match(url))) await fresh(url, url, cache).catch(() => {});
      // app.js?v=33 replaces app.js?v=32
      const { pathname, search } = new URL(url);
      for (const old of await cache.keys()) {
        const o = new URL(old.url);
        if (o.pathname === pathname && o.search !== search) await cache.delete(old);
      }
    }
  })());
});
