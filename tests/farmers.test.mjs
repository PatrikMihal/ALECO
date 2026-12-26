// Checks site/pre-farmarov/farmers.js: a farmer finds their place and gets the right e-mail prepared.
// Run: node --test tests/      (tests/test_page.py runs it too)
import assert from "node:assert/strict";
import { test } from "node:test";
await import("../site/contact.js");
await import("../site/hours.js");
await import("../site/pre-farmarov/farmers.js");
const { facts, find, letter, qrPath } = globalThis.AlecoFarmers;

const PLACES = [
  { id: "osm-n1", name: "Farma Uhliar", obec: "Šaľa", okres: "Šaľa", category: "farm" },
  { id: "bio-2", name: "Včelárstvo Púčik", obec: "Čadca", okres: "Čadca", category: "honey", products: "med lipový", phone: "+421 900 000 001",
    website: "https://vcely.example", hours: "Mo-Fr 08:00-17:00", address: "Lesná 5" },
  { id: "osm-n3", name: "Pekáreň", obec: "Dolná Čadca", okres: "Čadca", category: "bakery" },
  ...Array.from({ length: 20 }, (_, i) => ({ id: `osm-w${i}`, name: `Farma číslo ${i}`, obec: "Nitra", okres: "Nitra", category: "farm" })),
];

test("finds a place without accents, by any part of the name or village", () => {
  assert.deepEqual(find(PLACES, "pucik").map((p) => p.id), ["bio-2"]);
  assert.deepEqual(find(PLACES, "uhliar sala").map((p) => p.id), ["osm-n1"]);
  assert.deepEqual(find(PLACES, "Čadca").map((p) => p.id), ["bio-2", "osm-n3"]);
});

test("names that begin with the words come first, and the list stays short", () => {
  assert.equal(find(PLACES, "farma u")[0].id, "osm-n1");
  assert.equal(find(PLACES, "farma").length, 8);
});

test("too short a question finds nothing yet", () => {
  assert.deepEqual(find(PLACES, " f "), []);
  assert.deepEqual(find(PLACES, ""), []);
});

test("a correction shows what the map says now, so only the changes have to be written", () => {
  const { subject, body } = letter("oprava", PLACES[1], "https://example.org/?miesto=bio-2");
  assert.equal(subject, "ALECO: oprava údajov, Včelárstvo Púčik");
  for (const part of ["Včelárstvo Púčik, Čadca", "https://example.org/?miesto=bio-2", "Čo predávame: med lipový", "Kedy: Po–Pi 08:00–17:00", "Adresa: Lesná 5",
    "Telefón: +421 900 000 001", "Web: https://vcely.example"]) assert.ok(body.includes(part), part);
});

test("a correction of a place we know little about leaves room to fill in", () => {
  assert.match(letter("oprava", PLACES[0], "x").body, /Čo predávame:\nKedy:\nAdresa:\nTelefón:\nWeb:/);
});

test("what the map says about a place, and what it does not know yet", () => {
  assert.deepEqual(facts(PLACES[1]), [["Kde", "Lesná 5, Čadca"], ["Predaj", undefined], ["Ponuka", "med lipový"], ["Kedy", "Po–Pi 08:00–17:00"],
    ["Telefón", "+421 900 000 001"], ["Web", "vcely.example"]]);
  assert.deepEqual(facts(PLACES[0]).filter(([, value]) => !value).map(([name]) => name), ["Predaj", "Ponuka", "Kedy", "Telefón", "Web"]);
});

test("a checked place names its offer together with how it sells, so nothing seems to be missing", () => {
  assert.deepEqual(facts({ name: "Farma", obec: "Šaľa", how: "Predaj z dvora: syry" }).map(([name]) => name), ["Kde", "Predaj", "Kedy", "Telefón", "Web"]);
});

test("confirming, removing and adding", () => {
  assert.match(letter("sedi", PLACES[0], "x").body, /údaje .* sú správne/);
  assert.match(letter("odstranit", PLACES[0], "x").subject, /odstrániť miesto, Farma Uhliar/);
  assert.match(letter("nove").body, /Súhlasím so zverejnením/);
});

test("the e-mail goes to the address in the privacy notice", () => {
  const { mailto, CONTACT } = globalThis.AlecoContact;
  assert.equal(mailto("a b", "c\nd"), `mailto:${CONTACT}?subject=a%20b&body=c%0D%0Ad`);
});

test("a QR code becomes one drawing path with a square for every dark field", () => {
  const code = { getModuleCount: () => 3, isDark: (r, c) => (r + c) % 2 === 0 };
  assert.equal(qrPath(code), "M0 0h1v1h-1zM2 0h1v1h-1zM1 1h1v1h-1zM0 2h1v1h-1zM2 2h1v1h-1z");
});
