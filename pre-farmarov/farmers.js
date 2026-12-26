/* The farmers' page: find your place on the map, prepare the right e-mail about it, print a sign with a QR code.

   A plain script: index.html in this folder runs it, tests/farmers.test.mjs loads the same file in Node (without a page, so only
   the functions). Nothing typed here is sent anywhere; the visitor sends the e-mail from their own mailbox. */
(() => {
  "use strict";

  const fold = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /** The places whose name and village contain all the words, best matches first, at most eight. */
  function find(places, asked) {
    const q = fold(asked).trim(), words = q.split(/[^a-z0-9]+/).filter(Boolean);
    if (words.join("").length < 2) return [];
    const rank = (p) => {
      const name = fold(p.name), village = fold(p.obec);
      if (!words.every((w) => `${name} ${village}`.includes(w))) return -1;
      return name.startsWith(q) ? 0 : words.every((w) => name.includes(w)) ? 1 : village.startsWith(q) ? 2 : 3;
    };
    return places.map((p) => [rank(p), p]).filter(([r]) => r >= 0)
      .sort(([r1, a], [r2, b]) => r1 - r2 || a.name.localeCompare(b.name, "sk")).slice(0, 8).map(([, p]) => p);
  }

  /** One line per detail; what we do not know stays empty, ready to be filled in. */
  const lines = (rows) => rows.map(([name, value]) => `${name}:${value ? ` ${value}` : ""}\n`).join("");

  /** The e-mail for what the farmer wants: "sedi" (all is right), "oprava", "odstranit" or "nove" (not on the map yet). */
  function letter(what, p, link) {
    const place = p && `${p.name}, ${p.obec}\n${link}\n`;
    return {
      sedi: () => ({ subject: `ALECO: údaje sú správne, ${p.name}`,
        body: `Dobrý deň,\n\núdaje o našom mieste na mape ALECO sú správne a predávame priamo zákazníkom.\n\n${place}` }),
      oprava: () => ({ subject: `ALECO: oprava údajov, ${p.name}`,
        body: `Dobrý deň,\n\nposielam správne údaje o našom mieste na mape ALECO.\n\n${place}\n${lines([["Čo predávame", p.products],
          ["Kedy", p.hours && globalThis.AlecoHours.words(p.hours)], ["Adresa", p.address], ["Telefón", p.phone], ["Web", p.website]])}` }),
      odstranit: () => ({ subject: `ALECO: odstrániť miesto, ${p.name}`,
        body: `Dobrý deň,\n\nprosím, odstráňte toto miesto z mapy ALECO.\n\n${place}` }),
      nove: () => ({ subject: "ALECO: pridať miesto",
        body: `Dobrý deň,\n\nchceme byť na mape ALECO.\n\n${lines([["Názov"], ["Obec a adresa"], ["Čo predávame"], ["Kedy"], ["Telefón"], ["Web"]])}\n`
          + "Súhlasím so zverejnením týchto údajov na mape ALECO a v jej otvorených dátach.\n" }),
    }[what]();
  }

  /** What the map says about a place: [name, value]. The value is empty when we do not know it; a checked place names its offer
      together with how it sells. */
  function facts(p) {
    const street = p.address && fold(p.address).includes(fold(p.obec)) ? p.address : [p.address, p.obec].filter(Boolean).join(", ");
    return [["Kde", street], ["Predaj", p.how], ...(p.products || !p.how ? [[p.cert ? "Certifikované produkty" : "Ponuka", p.products]] : []),
      ["Kedy", p.hours && globalThis.AlecoHours.words(p.hours)], ["Telefón", p.phone], ["Web", p.website && p.website.replace(/^https?:\/\/(www\.)?|\/$/g, "")]];
  }

  /** A QR code as one drawing path, a square for every dark field. */
  function qrPath(code) {
    const n = code.getModuleCount(), out = [];
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (code.isDark(r, c)) out.push(`M${c} ${r}h1v1h-1z`);
    return out.join("");
  }

  globalThis.AlecoFarmers = { facts, find, letter, qrPath };
  if (typeof document === "undefined") return;

  /* ---------- the page ---------- */
  const { CONTACT, mailto } = globalThis.AlecoContact;
  const $ = (s) => document.querySelector(s);
  const HOME = new URL("../", location.href).href;  // the map, one folder up
  const linkTo = (p) => `${HOME}?miesto=${encodeURIComponent(p.id)}`;
  /** Count what people use, anonymously (GoatCounter, see the privacy notice). */
  const track = (path) => { try { window.goatcounter?.count?.({ path: `farmari/${path}`, title: `farmari/${path}`, event: true }); } catch { /* never in the way */ } };
  let places, chosen;

  /** The list of places, loaded when someone starts to look for theirs. */
  function load() {
    places ??= fetch(`${HOME}data/places.geojson`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then((d) => d.features.map((f) => f.properties));
    places.catch(() => { places = undefined; });  // the next try asks again
    return places;
  }

  /** Show the chosen place with everything that can be done about it. */
  function show(p) {
    chosen = p;
    $("#results").innerHTML = "";
    $("#mineName").textContent = p.name;
    $("#mineFacts").innerHTML = facts(p)
      .map(([name, value]) => `<dt>${name}</dt><dd${value ? "" : ' class="missing"'}>${value ? esc(value) : "nevieme"}</dd>`).join("");
    $("#mineMap").href = linkTo(p);
    $("#letter").hidden = true;
    $("#mine").hidden = $("#sign").hidden = false;
    $("#signName").textContent = p.name;
    const code = globalThis.qrcode(0, "M");  // 0: as small as the address allows; M: readable with 15% of it dirty or torn
    code.addData(linkTo(p));
    code.make();
    const n = code.getModuleCount();
    $("#signCode").innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 ${n + 8} ${n + 8}" role="img" aria-label="QR kód: ${esc(linkTo(p))}">`
      + `<path fill="#fff" d="M-4 -4h${n + 8}v${n + 8}h-${n + 8}z"/><path fill="#000" shape-rendering="crispEdges" d="${qrPath(code)}"/></svg>`;
    track("miesto");
  }

  /** Put the prepared e-mail on the page, so that it can be changed before it is sent. */
  function write(what) {
    const { subject, body } = letter(what, chosen, chosen && linkTo(chosen));
    $("#letterHint").textContent = what === "oprava" ? "Prepíšte alebo doplňte, čo nesedí, a pošlite nám to." : what === "nove" ? "Doplňte údaje a pošlite nám ich."
      : "Skontrolujte text a pošlite nám ho.";
    $("#letterSubject").textContent = subject;
    $("#letterBody").value = body;
    $("#letterBody").rows = body.split("\n").length + 1;
    $("#letterCopied").textContent = "";
    $("#letter").dataset.what = what;
    $("#letter").hidden = false;
    $("#letter").scrollIntoView({ block: "nearest" });
    $("#letterBody").focus({ preventScroll: true });
  }

  let latest = 0;
  /** Show the places that match what was typed so far. */
  async function search() {
    const asked = $("#mineSearch").value, turn = ++latest;
    if (fold(asked).trim().length < 2) { $("#results").innerHTML = ""; return; }
    let all;
    try { all = await load(); } catch { $("#results").innerHTML = "<li>Zoznam sa nepodarilo načítať. Skontrolujte pripojenie a skúste to znova.</li>"; return; }
    if (turn !== latest) return;  // something else was typed meanwhile
    const found = find(all, asked);
    $("#results").innerHTML = found.map((p) => `<li><button type="button" data-id="${esc(p.id)}"><strong>${esc(p.name)}</strong> ${esc(p.obec)}</button></li>`).join("")
      || "<li>Také miesto na mape nemáme. Skúste iný názov alebo obec, alebo sa nižšie pridajte.</li>";
  }

  $("#mineSearch").addEventListener("input", search);
  $("#mineForm").addEventListener("submit", (e) => { e.preventDefault(); search().then(() => $("#results button")?.focus()); });
  $("#results").addEventListener("click", async (e) => {
    const id = e.target.closest("button")?.dataset.id;
    if (id) { show((await load()).find((p) => p.id === id)); $("#mineName").focus(); }
  });
  document.addEventListener("click", (e) => { const b = e.target.closest("[data-letter]"); if (b) write(b.dataset.letter); });
  $("#letterSend").addEventListener("click", () => {
    track($("#letter").dataset.what);
    location.href = mailto($("#letterSubject").textContent, $("#letterBody").value);
  });
  $("#letterCopy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("#letterBody").value); $("#letterCopied").textContent = "Text je skopírovaný."; } catch {
      $("#letterBody").select();
      $("#letterCopied").textContent = "Text je označený, skopírujte ho.";
    }
  });
  // the class hides everything but the sign on paper (pages.css); printing the page itself still prints all of it
  $("#signPrint").addEventListener("click", () => { track("cedulka"); document.body.classList.add("sign-only"); window.print(); });
  window.addEventListener("afterprint", () => document.body.classList.remove("sign-only"));
  for (const s of document.querySelectorAll(".mail")) s.textContent = CONTACT;
  // the card on the map links here with the place already chosen
  const asked = new URL(location.href).searchParams.get("miesto");
  if (asked) load().then((all) => { const p = all.find((x) => x.id === asked); if (p) show(p); }, () => {});
})();
