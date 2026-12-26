/* Checks site/round.js: the shortest order for a shopping round and the links that open it in a map app.

   Run: node --test tests/            (tests/test_page.py runs it too, together with the Python tests) */
import assert from "node:assert/strict";
import { test } from "node:test";
import "../site/round.js";

const { order, length, googleUrl, mapyUrl, MAX } = globalThis.AlecoRound;
const stop = (id, lon, lat, address) => ({ id, c: [lon, lat], address });
const ids = (stops) => stops.map((s) => s.id).join(" ");

/** Every possible order, for comparing with the clever way. */
function permutations(items) {
  return items.length < 2 ? [items] : items.flatMap((x, i) => permutations([...items.slice(0, i), ...items.slice(i + 1)]).map((rest) => [x, ...rest]));
}

test("stops along a road are visited one after another", () => {
  const stops = [stop("c", 18.3, 48.5), stop("a", 18.1, 48.5), stop("d", 18.4, 48.5), stop("b", 18.2, 48.5)];
  assert.equal(ids(order(stops, [18.0, 48.5])), "a b c d");
  assert.equal(ids(order(stops, [18.5, 48.5])), "d c b a");
});
test("without a start the round begins at one of its ends", () => {
  const stops = [stop("c", 18.3, 48.5), stop("a", 18.1, 48.5), stop("b", 18.2, 48.5)];
  assert.ok(["a b c", "c b a"].includes(ids(order(stops, null))));
});
test("the order is really the shortest one", () => {
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let round = 0; round < 12; round++) {
    const stops = Array.from({ length: 6 }, (_, i) => stop(`s${i}`, 17 + random() * 5, 48 + random() * 1.5));
    const start = round % 2 ? [17 + random() * 5, 48 + random() * 1.5] : null;
    const best = Math.min(...permutations(stops).map((p) => length(p, start)));
    assert.ok(Math.abs(length(order(stops, start), start) - best) < 1e-9);
  }
});
test("ten stops are ordered at once", () => {
  const stops = Array.from({ length: MAX }, (_, i) => stop(`s${i}`, 17 + ((i * 37) % 50) / 10, 48 + ((i * 17) % 15) / 10));
  const before = performance.now();
  assert.equal(order(stops, [19, 48.5]).length, MAX);
  assert.ok(performance.now() - before < 150);
});
test("none and one", () => {
  assert.deepEqual(order([], null), []);
  assert.equal(ids(order([stop("a", 18, 48)], [19, 48])), "a");
  assert.equal(length([], null), 0);
});
test("length in kilometres as the crow flies", () => {
  const bratislavaTrnava = length([stop("tt", 17.588, 48.377)], [17.107, 48.148]);
  assert.ok(bratislavaTrnava > 42 && bratislavaTrnava < 46, String(bratislavaTrnava));
});

test("Google Maps gets the last stop as the destination and the others in order", () => {
  const url = new URL(googleUrl([stop("a", 18.1, 48.5), stop("b", 18.2, 48.6, "Hlavná 5, 951 01 Obec, Slovensko"), stop("c", 18.3, 48.7)]));
  assert.equal(url.origin + url.pathname, "https://www.google.com/maps/dir/");
  assert.equal(url.searchParams.get("api"), "1");
  assert.equal(url.searchParams.get("waypoints"), "48.5,18.1|Hlavná 5, 951 01 Obec, Slovensko");
  assert.equal(url.searchParams.get("destination"), "48.7,18.3");
  assert.equal(url.searchParams.get("travelmode"), "driving");
  assert.equal(url.searchParams.get("origin"), null);  // the phone knows where it is; the visitor's position never goes into a link
});
test("one stop needs no waypoints", () => assert.equal(new URL(googleUrl([stop("a", 18.1, 48.5)])).searchParams.get("waypoints"), null));
test("Mapy.com gets longitude first and the stops divided by semicolons", () => {
  const url = new URL(mapyUrl([stop("a", 18.1, 48.5), stop("b", 18.2, 48.6), stop("c", 18.3, 48.7), stop("d", 18.4, 48.8)]));
  assert.equal(url.origin + url.pathname, "https://mapy.com/fnc/v1/route");
  assert.equal(url.searchParams.get("waypoints"), "18.1,48.5;18.2,48.6;18.3,48.7");
  assert.equal(url.searchParams.get("end"), "18.4,48.8");
  assert.equal(url.searchParams.get("start"), null);
});
test("ten long addresses still fit into a link (Google allows 2,048 characters)", () => {
  const stops = Array.from({ length: MAX }, (_, i) => stop(`s${i}`, 18, 48, `Československých tankistov 12${i}/45, 841 06 Bratislava-Záhorská Bystrica, Slovensko`));
  assert.ok(googleUrl(stops).length <= 2048, String(googleUrl(stops).length));
});
