/* Search box: what to offer for an address, when to ask the address service (Photon) and what Enter does.

   A plain script: app.js uses window.AlecoSearch, tests/search.test.mjs runs the same file in Node.
   Texts are folded (small letters, no accents); a town is { f: its folded name, c: [lon, lat] }, an address { label, f: folded label, c }. */
(() => {
  "use strict";

  /** A number, a comma or a word for a street: "hlavna 10", "obchodna, bratislava", "hradne namestie". */
  const looksLikeAddress = (text) => /\d/.test(text) || text.includes(",")
    || /(^| )(ul|ulica|nam|namestie|cesta|trieda|nabrezie|street|square)( |\.|$)/.test(text);

  /** The towns an address names, at its end ("hlavna 10, kezmarok") or else at its start ("kosorin 152", "kezmarok, hradne namestie 10").
      The longest name wins; some names belong to two villages. */
  function townsIn(text, towns) {
    const words = text.replace(/,/g, " ").split(" ").filter(Boolean);
    const cuts = words.slice(1).map((_, i) => i + 1);
    const names = [...cuts.map((i) => words.slice(i)), ...cuts.reverse().map((i) => words.slice(0, i))].map((part) => part.join(" "));
    for (const name of names) {
      const found = towns.filter((t) => t.f === name);
      if (found.length) return found;
    }
    return [];
  }

  /** The address lies in the town: it says so, or it is close to the town's centre (streets of Petržalka say Bratislava). */
  function isIn(address, town) {
    const [dx, dy] = [(address.c[0] - town.c[0]) * 73, (address.c[1] - town.c[1]) * 111];  // kilometres; a degree is 73 × 111 km in Slovakia
    return address.f.endsWith(`, ${town.f}`) || Math.hypot(dx, dy) < 3;
  }

  /** The offers in their order: addresses in the named town, streets that carry its name ("Lipová 5" is a street in many towns and
      Lipová is also a village), the town itself, addresses elsewhere. */
  function offer(towns, addresses) {
    const rank = (a) => (towns.some((t) => isIn(a, t)) ? 0 : towns.some((t) => a.f.startsWith(`${t.f} `)) ? 1 : 2);
    const ranked = [[], [], []];
    for (const a of addresses) if (!towns.some((t) => a.f === t.f)) ranked[rank(a)].push({ kind: "addr", a });  // a bus stop "Kosorín" adds nothing to Kosorín
    return [...ranked[0], ...ranked[1], ...towns.map((v) => ({ kind: "obec", v })), ...ranked[2]];
  }

  /** Small letters, no accents, single spaces; without the postcode and the country that come with a copied address. */
  const plain = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/\b\d{3} ?\d{2}\b/g, " ").replace(/\s+/g, " ").replace(/[, ]+(slovensko|slovakia|slovenska republika)[, ]*$/, "").replace(/^[, ]+|[, ]+$/g, "");

  /** One search after another in the same box, each from the first letter to a choice. A text goes to the address service only when it
      looks like an address or nothing of ours fits it, so a plain town never leaves the page; and never after the search is over.
      The page gives: towns() = a promise that the town list is loaded; offers(text, addresses) = what fits, best first;
      ask(text) = a promise of addresses; show(items, waiting) = draw them; pick(item) = the choice; pause = ms without typing before we ask. */
  function searchBox({ towns, offers, ask, show, pick, pause = 350 }) {
    let run = null;  // the search going on: { items, done: nothing better can come, enter: Enter was pressed before that }

    /** End the search with its best find, or show what there is. */
    function finish(mine) {
      mine.done = true;
      if (mine.enter && mine.items.length) {
        run = null;
        pick(mine.items[0]);
      } else show(mine.items, false);
    }

    /** The text in the box has changed: a new search. */
    async function type(text) {
      const mine = run = { items: offers(text), done: false, enter: false };
      show(mine.items, false);
      await towns();
      if (run !== mine) return;
      mine.items = offers(text);
      const key = plain(text);
      if (key.length < 4 || (mine.items.length && !looksLikeAddress(key))) return finish(mine);
      show(mine.items, true);
      await new Promise((resolve) => setTimeout(resolve, pause));
      if (run !== mine) return;
      const found = await ask(text);
      if (run !== mine) return;
      mine.items = offers(text, found);
      finish(mine);
    }

    /** Enter: take the best find, now or as soon as it is sure. */
    function enter() {
      if (!run) return;
      run.enter = true;
      if (run.done) finish(run);
    }

    /** The visitor has chosen something or closed the list: no late answer may open it again. */
    function stop() {
      run = null;
    }

    /** The visitor has left the box. False when Enter was pressed and its answer is still on its way: then the search goes on. */
    function leave() {
      if (run?.enter && !run.done) return false;
      stop();
      return true;
    }

    return { type, enter, stop, leave };
  }

  globalThis.AlecoSearch = { townsIn, offer, looksLikeAddress, plain, searchBox };
})();
