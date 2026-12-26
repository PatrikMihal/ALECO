/* Checks site/search.js: which town an address names, what the search box offers first, and when it asks the address service.

   Run: node --test tests/            (tests/test_page.py runs it too, together with the Python tests) */
import assert from "node:assert/strict";
import { test } from "node:test";
import "../site/search.js";

const { townsIn, offer, looksLikeAddress, plain, searchBox } = globalThis.AlecoSearch;
const town = (f, lon, lat) => ({ f, c: [lon, lat] });
const [KEZMAROK, HUNCOVCE, PETRZALKA] = [town("kezmarok", 20.4306, 49.1357), town("huncovce", 20.3789, 49.1053), town("petrzalka", 17.1118, 48.1235)];
const [KOSORIN, LIPOVA] = [town("kosorin", 18.7919, 48.6386), town("lipova", 18.1667, 48.1)];
const TOWNS = [KEZMAROK, HUNCOVCE, PETRZALKA, KOSORIN, LIPOVA, town("stara lesna", 20.3, 49.1333), town("haniska", 21.25, 48.61), town("haniska", 21.24, 48.96)];
const HUNCOVCE_36 = { label: "Hlavná 10/36, Huncovce", f: "hlavna 10/36, huncovce", c: [20.3801, 49.1061] };
const KEZMAROK_10 = { label: "Baštová 10, Kežmarok", f: "bastova 10, kezmarok", c: [20.4331, 49.1379] };
const names = (items) => items.map((x) => (x.kind === "addr" ? x.a.label : x.v.f));

test("the town stands at the end of the address, with or without a comma and a postcode", () => {
  for (const text of ["hlavna 10, kezmarok", "hlavna 10 kezmarok", "hlavna 10/20,kezmarok", "hlavna 10, 060 01 kezmarok", "hlavna 10 06001 kezmarok",
    "hradne namestie kezmarok"]) assert.deepEqual(townsIn(text, TOWNS), [KEZMAROK], text);
  assert.deepEqual(townsIn("hlavna 10 stara lesna", TOWNS).map((t) => t.f), ["stara lesna"]);
  assert.equal(townsIn("hlavna 5, haniska", TOWNS).length, 2);
});
test("half a name is no town yet", () => {
  for (const text of ["hlavna 10", "hlavna 10,", "hlavna 10, kez", "kosor 152"]) assert.deepEqual(townsIn(text, TOWNS), [], text);
});
test("the town may stand first: villages without streets have only house numbers", () => {
  for (const text of ["kosorin 152", "kosorin, c. 152"]) assert.deepEqual(townsIn(text, TOWNS), [KOSORIN], text);
  for (const text of ["kezmarok, hradne namestie 10", "kezmarok nova 12"]) assert.deepEqual(townsIn(text, TOWNS), [KEZMAROK], text);
  assert.deepEqual(townsIn("stara lesna 12", TOWNS).map((t) => t.f), ["stara lesna"]);
  assert.deepEqual(townsIn("kezmarok 5, huncovce", TOWNS), [HUNCOVCE], "the end counts more");
});
test("a street the town does not have: the town itself comes before the streets of its neighbours", () => {
  // December 2026: "Hlavná 10, Kežmarok" offered Stará Lesná and Huncovce, but not Kežmarok
  assert.deepEqual(names(offer([KEZMAROK], [HUNCOVCE_36])), ["kezmarok", "Hlavná 10/36, Huncovce"]);
  assert.deepEqual(names(offer([KEZMAROK], [])), ["kezmarok"]);
});
test("an address in the named town comes first of all", () => {
  assert.deepEqual(names(offer([KEZMAROK], [HUNCOVCE_36, KEZMAROK_10])), ["Baštová 10, Kežmarok", "kezmarok", "Hlavná 10/36, Huncovce"]);
});
test("a part of a city: its addresses carry the city's name", () => {
  const street = { label: "Mlynarovičova 5, Bratislava", f: "mlynarovicova 5, bratislava", c: [17.1239, 48.1172] };
  assert.deepEqual(names(offer([PETRZALKA], [street])), ["Mlynarovičova 5, Bratislava", "petrzalka"]);
});
test("a street with the name of a village: the streets first, then the village", () => {
  const street = { label: "Lipová 422/5, Čierny Balog", f: "lipova 422/5, cierny balog", c: [19.65, 48.747] };
  assert.deepEqual(names(offer([LIPOVA], [HUNCOVCE_36, street])), ["Lipová 422/5, Čierny Balog", "lipova", "Hlavná 10/36, Huncovce"]);
});
test("something on the map that only repeats the town's name is left out", () => {
  const stop = { label: "Kosorín", f: "kosorin", c: [18.79, 48.64] };
  assert.deepEqual(names(offer([KOSORIN], [stop])), ["kosorin"]);
});
test("a typed text loses its accents, postcode and country", () => {
  for (const [text, expected] of [["  Hradné   námestie 10 ", "hradne namestie 10"], ["966 24 Kosorín", "kosorin"], ["06001 Kežmarok, Slovensko", "kezmarok"],
    ["Kosorín 152, 966 24 Kosorín, Slovensko", "kosorin 152, kosorin"], ["Obchodná 157 851 01 Bratislava", "obchodna 157 bratislava"],
    ["Hlavná 1234/10, Senec,", "hlavna 1234/10, senec"], ["Chute Slovenska", "chute slovenska"]]) assert.equal(plain(text), expected);
});
test("without a town the addresses stay as they came", () => {
  assert.deepEqual(names(offer([], [HUNCOVCE_36, KEZMAROK_10])), ["Hlavná 10/36, Huncovce", "Baštová 10, Kežmarok"]);
});

/** A search box with a town list, an address service and a page that only write down what happens. */
function make({ ours = {}, answers = {}, towns = Promise.resolve() } = {}) {
  const log = { asked: [], shown: [], picked: [] };
  const box = searchBox({
    towns: () => towns,
    offers: (text, found = []) => [...(ours[text] || []), ...found],
    ask: (text) => { log.asked.push(text); return answers[text] || Promise.resolve([]); },
    show: (items, waiting) => log.shown.push([items, waiting]),
    pick: (item) => log.picked.push(item),
    pause: 5,
  });
  return { box, log, last: () => log.shown.at(-1) };
}
/** An answer that comes when we say so. */
function later() {
  let come;
  const answer = new Promise((resolve) => { come = resolve; });
  return { answer, come };
}
const wait = (ms = 25) => new Promise((resolve) => setTimeout(resolve, ms));

test("what looks like an address", () => {
  for (const text of ["hlavna 10", "obchodna, bratislava", "hradne namestie", "ul. slobody", "main street"]) assert.ok(looksLikeAddress(text), text);
  for (const text of ["pezinok", "nova ves nad zitavou", "vajcia bratislava", "eurovea", "ulic"]) assert.ok(!looksLikeAddress(text), text);
});
test("a town typed quickly and confirmed with Enter: picked at once, no list afterwards, and its name never leaves the page", async () => {
  // December 2026: the list opened again over the results and "Pezinok" went to the address service
  const { box, log } = make({ ours: { Pezinok: ["Pezinok"] } });
  box.type("Pezinok");
  box.enter();
  await wait(0);
  assert.deepEqual(log.picked, ["Pezinok"]);
  const shown = log.shown.length;
  await wait();
  assert.deepEqual([log.asked, log.shown.length], [[], shown]);
});
test("only a text that nothing of ours fits, or an address, goes to the address service", async () => {
  const { box, log } = make({ ours: { Pezinok: ["Pezinok"], "902 01 Pezinok": ["Pezinok"], "Farma 5": ["Farma 5"] } });
  for (const text of ["Pezinok", "902 01 Pezinok", "Eurovea", "Farma 5", "a 5", "ab"]) { box.type(text); await wait(); }
  assert.deepEqual(log.asked, ["Eurovea", "Farma 5"]);
});
test("Enter before the answer: the best find is taken when the answer comes", async () => {
  const { answer, come } = later();
  const { box, log, last } = make({ ours: { "Farma 5": ["Farma 5"] }, answers: { "Hlavná 10": answer } });
  box.type("Hlavná 10");
  box.enter();
  await wait();
  assert.deepEqual([log.picked, last()], [[], [[], true]]);
  come(["Hlavná 10, Senec", "Hlavná 10, Galanta"]);
  await wait(0);
  assert.deepEqual(log.picked, ["Hlavná 10, Senec"]);
});
test("Enter after the answer takes the best find too", async () => {
  const { box, log } = make({ answers: { Eurovea: Promise.resolve(["Eurovea, Bratislava"]) } });
  box.type("Eurovea");
  await wait();
  box.enter();
  assert.deepEqual(log.picked, ["Eurovea, Bratislava"]);
  box.enter();  // the search is over
  assert.equal(log.picked.length, 1);
});
test("after a choice or an Escape a late answer opens nothing", async () => {
  const { answer, come } = later();
  const { box, log } = make({ answers: { "Hlavná 10": answer } });
  box.type("Hlavná 10");
  await wait();
  box.stop();
  const shown = log.shown.length;
  come(["Hlavná 10, Senec"]);
  await wait();
  assert.deepEqual([log.shown.length, log.picked], [shown, []]);
});
test("a newer text: the answer for the older one is dropped", async () => {
  const { answer, come } = later();
  const { box, last } = make({ answers: { "Hlavná 1": answer, "Hlavná 10": Promise.resolve(["Hlavná 10, Senec"]) } });
  box.type("Hlavná 1");
  await wait();
  box.type("Hlavná 10");
  await wait();
  come(["Hlavná 1, Trnava"]);
  await wait();
  assert.deepEqual(last(), [["Hlavná 10, Senec"], false]);
});
test("letters typed one after another ask only once, after the pause", async () => {
  const { box, log } = make();
  for (const text of ["Eurov", "Eurove", "Eurovea"]) box.type(text);
  await wait();
  assert.deepEqual(log.asked, ["Eurovea"]);
});
test("leaving the box drops the search, but not when Enter was pressed and the answer is on its way", async () => {
  const { answer, come } = later();
  const { box, log } = make({ answers: { "Hlavná 10": answer } });
  box.type("Hlavná 10");
  assert.equal(box.leave(), true);
  box.type("Hlavná 10");
  box.enter();
  assert.equal(box.leave(), false);
  await wait();
  come(["Hlavná 10, Senec"]);
  await wait(0);
  assert.deepEqual(log.picked, ["Hlavná 10, Senec"]);
});
test("nothing found: the page is told so and the list closes when the visitor leaves", async () => {
  const { box, log, last } = make();
  box.type("xqzv 12");
  box.enter();
  await wait();
  assert.deepEqual([log.picked, last(), box.leave()], [[], [[], false], true]);
});
test("the towns are still loading: the search waits for them", async () => {
  const { answer: towns, come } = later();
  const ours = {};
  const { box, log } = make({ ours, towns });
  box.type("Pezinok");
  box.enter();
  await wait();
  assert.deepEqual([log.asked, log.picked], [[], []]);
  ours.Pezinok = ["Pezinok"];
  come();
  await wait();
  assert.deepEqual([log.asked, log.picked], [[], ["Pezinok"]]);
});
