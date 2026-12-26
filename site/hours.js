/* Opening hours: is a place open right now, and until when.

   Reads the simple OpenStreetMap form nearly all our places use ("Mo-Fr 08:00-12:00,13:00-17:00; Sa 08:00-12:00; PH off",
   with seasons such as "Apr-Oct Mo-Fr ..."). Whatever it cannot read is unknown, never a guess. The clock is always Slovak.
   A plain script: app.js uses window.AlecoHours, tests/hours.test.mjs runs the same file in Node. */
(() => {
  "use strict";

  const DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAY = `(?:${DAYS.join("|")}|PH)`, MONTH = `(?:${MONTHS.join("|")})(?: \\d\\d?)?`, TIME = "\\d\\d?:\\d\\d-\\d\\d?:\\d\\d";
  const list = (x) => `${x}(?:-${x})?(?:,${x}(?:-${x})?)*`;  // "Mo-We,Fr"
  // season (group 1, with ":" when it also holds for the rules after it), days (3), hours or "off" (4)
  const RULE = new RegExp(`^(?:(${list(MONTH)})(:)? ?)?(?:(${list(DAY)}) ?)?(${TIME}(?:,${TIME})*|off|closed)$`);
  const FULL_DAY = 1440;  // minutes

  /** The date some days later, as { y, m, d, wd } with wd 0 for Monday. */
  function shift({ y, m, d }, days) {
    const t = new Date(Date.UTC(y, m - 1, d + days));
    return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate(), wd: (t.getUTCDay() + 6) % 7 };
  }

  /** Easter Sunday of a year, by the usual Gregorian formula, as month * 100 + day. */
  function easter(y) {
    const a = y % 19, b = Math.floor(y / 100), c = y % 100, e = Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3);
    const h = (19 * a + b - Math.floor(b / 4) - e + 15) % 30, k = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - h - (c % 4)) % 7;
    const n = h + k - 7 * Math.floor((a + 11 * h + 22 * k) / 451) + 114;
    return Math.floor(n / 31) * 100 + (n % 31) + 1;
  }

  /** Is the date a public holiday (act 241/1993)? { shut } says whether shops may not make staff sell on it (Labour Code, § 94);
      Easter Sunday is no day off by name, but shops are shut. On 24 December that starts at noon. */
  function holiday(y, m, d) {
    const day = m * 100 + d, sunday = easter(y);
    const near = (n) => { const x = shift({ y, m: Math.floor(sunday / 100), d: sunday % 100 }, n); return x.m * 100 + x.d; };
    if ([101, 1224, 1225, 1226, near(-2), sunday].includes(day)) return { shut: true };
    const working = y === 2026 && (day === 508 || day === 915);  // working days in 2026 only (§ 4b)
    return [106, near(1), 501, 508, 705, 829, 915, 1101].includes(day) && !working ? { shut: false } : null;
  }

  /** "Mo-We,Fr" and the like as a test: does the value fall into one of the ranges, also around the end of the week or year? */
  function inRanges(text, value, position) {
    return text.split(",").some((range) => {
      const [from, to] = range.split("-").map(position);
      const last = to ?? position(range, true);
      return from <= last ? value >= from && value <= last : value >= from || value <= last;
    });
  }

  /** The rules of one text, or null when any part of it cannot be read. */
  const cache = new Map();
  function parse(text) {
    if (cache.has(text)) return cache.get(text);
    let season = "", rules = [];
    const tidy = String(text || "").replace(/\s*([-,;])\s*/g, "$1").replace(/\s+/g, " ")
      .replace(new RegExp(`(${DAY})(\\d)`, "g"), "$1 $2").trim().replace(/;$/, "");
    // "Mo-Fr 06:00-18:00,Sa 06:00-12:00": a comma before a day that follows hours starts a rule that adds to the earlier ones
    const parts = tidy.replace(new RegExp(`(\\d\\d:\\d\\d|off),(?=${DAY})`, "g"), "$1;+").split(";").map((p) => p.trim());
    if (tidy === "24/7") rules = [{ always: true, times: [[0, FULL_DAY]] }];
    else for (const part of parts) {
      const m = RULE.exec(part.replace("+", ""));
      const times = m && (/^\d/.test(m[4]) ? m[4].split(",").map((r) => r.split("-").map((t) => { const [h, min] = t.split(":").map(Number); return h * 60 + min; })) : []);
      if (!m || times.some(([a, b]) => a >= FULL_DAY || b > 2 * FULL_DAY || a === b)) { rules = null; break; }
      if (m[1]) season = m[2] ? m[1] : "";
      rules.push({ season: m[1] || season, days: m[3] || "", adds: part[0] === "+", times: times.map(([a, b]) => [a, b < a ? b + FULL_DAY : b]) });
    }
    cache.set(text, rules);
    return rules;
  }

  /** The opening times of one day as [from, to] in minutes (to can run past midnight), and whether a holiday makes them unsure. */
  function dayTimes(rules, day) {
    const inSeason = (r) => !r.season || inRanges(r.season, day.m * 100 + day.d, (x, end) => {
      const [name, date] = x.split(" ");
      return (MONTHS.indexOf(name) + 1) * 100 + (date ? +date : end ? 31 : 1);
    });
    const position = (x) => DAYS.indexOf(x);
    const off = holiday(day.y, day.m, day.d);
    const forHoliday = off ? rules.filter((r) => inSeason(r) && (r.always || /PH/.test(r.days))) : [];
    const weekly = rules.filter((r) => inSeason(r) && (!r.days || inRanges(r.days.replace(/,?PH/g, "").replace(/^,/, "") || "-", day.wd, position)));
    let times = [];
    for (const r of forHoliday.length ? forHoliday : weekly) times = r.adds ? [...times, ...r.times] : r.times;  // later rules replace earlier ones
    return { times, unsure: !!off && !forHoliday.length };
  }

  const clock = (min) => `${String(Math.floor(min / 60) % 24).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;

  /** Open or closed at a moment { y, m, d, min }; null when the hours are missing or cannot be read.
      open: until "17:00" ("" when it never closes). closed: next { days, time }, the next opening we are sure of.
      unsure: a public holiday, and the place does not say what it does on holidays. */
  function status(text, t) {
    const rules = parse(text);
    if (!rules || !rules.length) return null;
    const today = dayTimes(rules, shift(t, 0)), before = dayTimes(rules, shift(t, -1));
    const open = [...today.times, ...before.times.map(([a, b]) => [a - FULL_DAY, b - FULL_DAY])].find(([a, b]) => t.min >= a && t.min < b);
    if (open) {
      let end = open[1];
      // open until midnight and again from midnight: follow it on, a week of that means it never closes
      for (let day = 1; end === day * FULL_DAY && day < 8; day++) {
        const on = dayTimes(rules, shift(t, day)).times.find(([a]) => a === 0);
        if (!on) break;
        end = day * FULL_DAY + on[1];
      }
      return { open: true, until: end > 7 * FULL_DAY ? "" : clock(end), next: null, unsure: today.unsure };
    }
    for (let days = 0; days < 15; days++) {
      const { times, unsure } = days ? dayTimes(rules, shift(t, days)) : today;
      const from = times.map(([a]) => a).filter((a) => days || a > t.min).sort((a, b) => a - b)[0];
      if (from !== undefined && (!unsure || !days)) return { open: false, until: "", next: { days, wd: shift(t, days).wd, time: clock(from) }, unsure: today.unsure };
    }
    return { open: false, until: "", next: null, unsure: today.unsure };
  }

  // scripts/build_pages.py has the same Slovak words (HOURS); tests/test_build_pages.py compares them
  const WORDS_SK = {
    Mo: "Po", Tu: "Ut", We: "St", Th: "Št", Fr: "Pi", Sa: "So", Su: "Ne", PH: "sviatky", off: "zatvorené", closed: "zatvorené", "24/7": "nonstop",
    Jan: "jan.", Feb: "feb.", Mar: "mar.", Apr: "apr.", May: "máj", Jun: "jún", Jul: "júl", Aug: "aug.", Sep: "sep.", Oct: "okt.", Nov: "nov.", Dec: "dec.",
  };
  const WORDS_EN = { PH: "public holidays", off: "closed" };

  const DATE = new RegExp(`\\b(${MONTHS.join("|")}) (\\d\\d?)(?!\\d|:\\d)`, "g");  // "Apr 01", but not "Nov 08:00"

  /** Opening hours as people write them: "Po–Pi 08:00–17:00; So zatvorené". scripts/build_pages.py hours() does the same in Python. */
  function words(text, english) {
    const dict = english ? WORDS_EN : WORDS_SK;
    const weeks = (first) => (english ? `${first % 2 ? "odd" : "even"} weeks` : `${first % 2 ? "nepárne" : "párne"} týždne`);
    return text.replace(/\bopen (?=")/g, "").replace(/\bweek (\d+)-(\d+)\/2\b/g, (m, from, to) => `${weeks(+from)} ${+from}-${+to}`)
      .replace(DATE, (m, month, day) => (english ? m : `${+day}. ${month}`))
      .replace(/24\/7|\b(?:[A-Z][a-z]{1,2}|PH|off|closed)\b/g, (m) => dict[m] || m).replace(/,(?=\S)/g, ", ").replace(/(\S)-(?=\S)/g, "$1–");
  }

  /** A moment in Slovakia as { y, m, d, min }, wherever the visitor is. */
  function moment(date = new Date()) {
    const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Bratislava", hourCycle: "h23", year: "numeric", month: "numeric",
      day: "numeric", hour: "numeric", minute: "numeric" }).formatToParts(date);
    const get = (type) => +parts.find((p) => p.type === type).value;
    return { y: get("year"), m: get("month"), d: get("day"), min: get("hour") * 60 + get("minute") };
  }

  globalThis.AlecoHours = { status, holiday, moment, words };
})();
