/* Checks site/hours.js: is a place open at a given moment, until when, and what we say on public holidays.

   Run: node --test tests/            (tests/test_page.py runs it too, together with the Python tests) */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import "../site/hours.js";

const { moment, status, holiday, words } = globalThis.AlecoHours;

/** The answer for a moment in Slovakia, given as "2027-01-12 10:00"; short: "open 17:00", "closed 1d 08:00", "?" when not sure. */
function at(when, hours) {
  const [day, time] = when.split(" ");
  const [y, m, d] = day.split("-").map(Number), [h, min] = time.split(":").map(Number);
  const s = status(hours, { y, m, d, min: h * 60 + min });
  if (!s) return "unknown";
  const text = s.open ? `open ${s.until || "always"}` : s.next ? `closed ${s.next.days}d ${s.next.time}` : "closed";
  return text + (s.unsure ? " ?" : "");
}

// 12 January 2027 is an ordinary Tuesday, 15 January a Friday, 16 January a Saturday
test("open, and until when", () => assert.equal(at("2027-01-12 10:00", "Mo-Fr 08:00-17:00"), "open 17:00"));
test("closing time itself is closed", () => assert.equal(at("2027-01-12 17:00", "Mo-Fr 08:00-17:00"), "closed 1d 08:00"));
test("before opening", () => assert.equal(at("2027-01-12 07:59", "Mo-Fr 08:00-17:00"), "closed 0d 08:00"));
test("the weekend is skipped", () => assert.equal(at("2027-01-15 18:00", "Mo-Fr 08:00-17:00"), "closed 3d 08:00"));
test("lunch break", () => assert.equal(at("2027-01-12 12:30", "Mo-Fr 08:00-12:00,13:00-17:00"), "closed 0d 13:00"));
test("morning and afternoon written as two rules with a comma", () => {
  assert.equal(at("2027-01-12 09:00", "Mo-Fr 08:00-12:30, Mo-Fr 13:00-16:00"), "open 12:30");
  assert.equal(at("2027-01-12 14:00", "Mo-Fr 08:00-12:30, Mo-Fr 13:00-16:00"), "open 16:00");
});
test("round the clock", () => assert.equal(at("2027-01-12 03:00", "24/7"), "open always"));
test("round the clock, written as hours", () => assert.equal(at("2027-01-12 03:00", "Mo-Su 00:00-24:00"), "open always"));
test("a later rule changes an earlier one", () => assert.equal(at("2027-01-17 10:00", "Mo-Su 08:00-18:00; Su off"), "closed 1d 08:00"));
test("a day that is not mentioned is closed", () => assert.equal(at("2027-01-16 10:00", "Mo,We,Fr 08:00-17:00"), "closed 2d 08:00"));
test("days around the end of the week", () => assert.equal(at("2027-01-17 10:00", "Fr-Mo 09:00-12:00"), "open 12:00"));
test("past midnight belongs to the evening before", () => assert.equal(at("2027-01-16 01:00", "Fr 17:00-02:00"), "open 02:00"));
test("past midnight, but not the evening after", () => assert.equal(at("2027-01-15 01:00", "Fr 17:00-02:00"), "closed 0d 17:00"));

test("summer hours only in summer", () => {
  const hours = "Mo-Fr 07:30-17:00; Sa 07:00-12:30; Jul-Aug Mo-Fr 07:30-15:30";
  assert.equal(at("2027-01-12 16:00", hours), "open 17:00");
  assert.equal(at("2027-07-13 16:00", hours), "closed 1d 07:30");
  assert.equal(at("2027-07-10 08:00", hours), "open 12:30");
});
test("a season holds until the next one is named", () => {
  const hours = "Apr-Sep: Mo-Fr 06:00-19:00; Sa 06:00-17:00; Su 07:00-15:00; Oct-Mar: Mo-Fr 07:00-18:00; Sa 07:00-16:00; Su 08:00-15:00";
  assert.equal(at("2027-06-12 16:30", hours), "open 17:00");
  assert.equal(at("2027-01-16 16:30", hours), "closed 1d 08:00");
});
test("seasons with days of the month, and a comma before Saturday", () => {
  const hours = "Apr 01-Oct 31: Mo-Fr 06:00-18:00, Sa 06:00-12:00; Nov 01-Mar 31: Mo-Fr 07:00-17:00, Sa 07:00-12:00; PH off";
  assert.equal(at("2027-10-30 11:00", hours), "open 12:00");
  assert.equal(at("2027-10-29 17:30", hours), "open 18:00");
  assert.equal(at("2027-11-02 17:30", hours), "closed 1d 07:00");
  assert.equal(at("2027-01-16 06:30", hours), "closed 0d 07:00");
});
test("two seasons in one rule", () => {
  const hours = "Apr-Oct Mo-Fr 06:00-19:00; Jan-Mar,Nov-Dec Mo-Fr 07:00-17:00";
  assert.equal(at("2027-12-01 18:00", hours), "closed 1d 07:00");
  assert.equal(at("2027-05-04 18:00", hours), "open 19:00");
});

test("careless typing is understood", () => {
  assert.equal(at("2027-01-17 17:00", "Fr-Sa 17:00-22:00; Su16:00-21:00"), "open 21:00");
  assert.equal(at("2027-01-12 16:00", "Mo-Th 15:00 - 20:00; Fr-Sa off; Su 15:00 - 20:30"), "open 20:00");
  assert.equal(at("2027-01-16 16:00", "Mo -Fr 10:00-19:00; Sa 09:00-13:00, 15:00-20:00"), "open 20:00");
  assert.equal(at("2027-01-17 18:00", "Mo-Th, Su 17:15-21:00"), "open 21:00");
  assert.equal(at("2027-01-16 09:00", "Mo-Fr 08:00-18:00; Sa  08:00-12:00"), "open 12:00");
});
test("what we cannot read is unknown, never a guess", () => {
  for (const hours of ['"reservation by phone"', '"by availability"', "", null, "Mo-Fr 08:00+", "sunrise-sunset", "Mo-Fr 25:00-26:00",
    'Mo-Su 06:30-18:00 open "bistro"; Mo-Su 18:00-22:00 open "bar"',
    "Mo-Fr 09:00-12:30,13:00-17:30; week 01-31/2 Sa 09:00-12:30", "po-pia 8-17"]) assert.equal(at("2027-01-12 10:00", hours), "unknown", hours);
});

test("on a public holiday ordinary hours are not certain", () => {
  assert.equal(at("2027-01-06 10:00", "Mo-Fr 08:00-17:00"), "open 17:00 ?");
  assert.equal(at("2026-12-26 10:00", "Mo-Sa 08:00-17:00"), "open 17:00 ?");
});
test("a holiday with its own hours is certain", () => {
  assert.equal(at("2027-01-06 10:00", "Mo-Fr 08:00-17:00; PH off"), "closed 1d 08:00");
  assert.equal(at("2027-01-06 10:00", "PH off; Mo-Fr 08:00-17:00"), "closed 1d 08:00");
  assert.equal(at("2027-01-06 10:00", "Mo-Fr 08:00-17:00; PH 09:00-12:00"), "open 12:00");
  assert.equal(at("2027-01-06 10:00", "Mo-Su,PH 08:00-20:00"), "open 20:00");
  assert.equal(at("2026-12-25 10:00", "24/7"), "open always");
});
test("the next opening is never promised for a holiday without its own hours", () =>
  assert.equal(at("2027-01-05 18:00", "Mo-Fr 08:00-17:00"), "closed 2d 08:00"));

test("days off by law 241/1993, and the days when shops may not make staff sell (Labour Code, § 94)", () => {
  const off = [[1, 1], [1, 6], [3, 26], [3, 28], [3, 29], [5, 1], [5, 8], [7, 5], [8, 29], [9, 15], [11, 1], [12, 24], [12, 25], [12, 26]];
  const found = [];
  for (let day = new Date(Date.UTC(2027, 0, 1)); day.getUTCFullYear() === 2027; day.setUTCDate(day.getUTCDate() + 1)) {
    if (holiday(2027, day.getUTCMonth() + 1, day.getUTCDate())) found.push([day.getUTCMonth() + 1, day.getUTCDate()]);
  }
  assert.deepEqual(found, off);  // Easter 2027 is on 28 March; 1 September, 28 October and 17 November are working days
  assert.equal(holiday(2026, 5, 8), null);  // only in 2026 were 8 May and 15 September working days
  assert.equal(holiday(2026, 9, 15), null);
  assert.equal(holiday(2028, 4, 14)?.shut, true);  // Good Friday 2028
  for (const [m, d] of [[1, 1], [3, 26], [3, 28], [12, 24], [12, 25], [12, 26]]) assert.equal(holiday(2027, m, d).shut, true, `${d}. ${m}.`);
  for (const [m, d] of [[1, 6], [3, 29], [5, 1], [5, 8], [7, 5], [8, 29], [9, 15], [11, 1]]) assert.equal(holiday(2027, m, d).shut, false, `${d}. ${m}.`);
});

test("hours in words, on the card and in the e-mail of a farmer", () => {
  assert.equal(words("Mo-Fr 08:00-17:00; Sa off; PH off"), "Po–Pi 08:00–17:00; So zatvorené; sviatky zatvorené");
  assert.equal(words("Apr-Oct: Mo,We 09:00-12:00; 24/7"), "apr.–okt.: Po, St 09:00–12:00; nonstop");
  assert.equal(words("Mo-Fr 08:00-17:00; Su,PH off", true), "Mo–Fr 08:00–17:00; Su, public holidays closed");
  assert.equal(words('Mo-Su "podľa dohody"'), 'Po–Ne "podľa dohody"');
  assert.equal(words("Mo-Fr 07:00-17:00; PH closed"), "Po–Pi 07:00–17:00; sviatky zatvorené");
  assert.equal(words('Mo-Su 06:30-18:00 open "bistro"'), 'Po–Ne 06:30–18:00 "bistro"');
  assert.equal(words("Apr 01-Oct 31: Mo-Fr 06:00-18:00; Nov 08:00-12:00"), "1. apr.–31. okt.: Po–Pi 06:00–18:00; nov. 08:00–12:00");
  assert.equal(words("week 01-31/2 Sa 09:00-12:30; week 02-52/2 Su off"), "nepárne týždne 1–31 So 09:00–12:30; párne týždne 2–52 Ne zatvorené");
  assert.equal(words("week 01-31/2 Sa 09:00-12:30; Apr 01-Oct 31 PH closed", true), "odd weeks 1–31 Sa 09:00–12:30; Apr 01–Oct 31 public holidays closed");
});

test("the clock is Slovak wherever the visitor is", () => {
  assert.deepEqual(moment(new Date("2027-01-11T23:30:00Z")), { y: 2027, m: 1, d: 12, min: 30 });
  assert.deepEqual(moment(new Date("2027-07-01T10:05:00Z")), { y: 2027, m: 7, d: 1, min: 12 * 60 + 5 });
});

test("nearly all opening hours on the map can be read", () => {
  const places = JSON.parse(readFileSync(new URL("../site/data/places.geojson", import.meta.url), "utf8")).features.map((f) => f.properties);
  const hours = places.map((p) => p.hours).filter(Boolean);
  const unread = hours.filter((h) => !status(h, { y: 2027, m: 1, d: 12, min: 600 }));
  assert.ok(hours.length > 400, `only ${hours.length} places have opening hours`);
  assert.ok(unread.length <= hours.length * 0.02, `cannot read: ${unread.join(" | ")}`);
});
