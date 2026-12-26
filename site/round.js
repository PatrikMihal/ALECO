/* Shopping round: the shortest order for the chosen places and the links that open it in a map app.

   A plain script: app.js uses window.AlecoRound, tests/round.test.mjs runs the same file in Node. */
(() => {
  "use strict";

  const MAX = 10;  // Google Maps takes nine stops on the way and the destination

  /** Kilometres between two [lon, lat] points as the crow flies. */
  function km([lo1, la1], [lo2, la2]) {
    const r = Math.PI / 180, dLa = (la2 - la1) * r, dLo = (lo2 - lo1) * r;
    const h = Math.sin(dLa / 2) ** 2 + Math.cos(la1 * r) * Math.cos(la2 * r) * Math.sin(dLo / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  }

  /** The length of a round in the given order, from the start (or from the first stop when there is none) to the last stop. */
  function length(stops, start) {
    const points = [...(start ? [start] : []), ...stops.map((s) => s.c)];
    return points.slice(1).reduce((sum, p, i) => sum + km(points[i], p), 0);
  }

  /** The stops in the order with the shortest way (exact: for every set of visited stops it keeps the best way that ends at each stop). */
  function order(stops, start) {
    const n = stops.length;
    if (n < 2) return [...stops];
    const best = Array.from({ length: 1 << n }, () => []);  // best[visited][last] = { way, before }
    stops.forEach((s, i) => { best[1 << i][i] = { way: start ? km(start, s.c) : 0, before: -1 }; });
    for (let visited = 1; visited < 1 << n; visited++) {
      for (let last = 0; last < n; last++) {
        const here = best[visited][last];
        if (!here) continue;
        for (let next = 0; next < n; next++) {
          if (visited & (1 << next)) continue;
          const set = visited | (1 << next), way = here.way + km(stops[last].c, stops[next].c);
          if (!best[set][next] || way < best[set][next].way) best[set][next] = { way, before: last };
        }
      }
    }
    let visited = (1 << n) - 1, last = best[visited].reduce((a, b, i, all) => (b.way < all[a].way ? i : a), 0);
    const out = [];
    while (last >= 0) {
      out.unshift(stops[last]);
      const before = best[visited][last].before;
      visited &= ~(1 << last);
      last = before;
    }
    return out;
  }

  /** What Google should look for: the address where our point is only the middle of the village, otherwise the point. */
  const target = (s) => s.address || `${s.c[1]},${s.c[0]}`;

  /** Google Maps directions through all stops, from where the phone is. Phones without the app show only the first few stops.
      https://developers.google.com/maps/documentation/urls/get-started#directions-action */
  function googleUrl(stops) {
    const p = new URLSearchParams({ api: "1", travelmode: "driving", destination: target(stops.at(-1)) });
    if (stops.length > 1) p.set("waypoints", stops.slice(0, -1).map(target).join("|"));
    return `https://www.google.com/maps/dir/?${p}`;
  }

  /** The same in Mapy.com, which takes points only. https://developer.mapy.com/further-uses-of-mapycz/mapy-cz-url/ */
  function mapyUrl(stops) {
    const point = (s) => s.c.join(",");
    const p = new URLSearchParams({ mapset: "traffic", routeType: "car_fast_traffic", end: point(stops.at(-1)) });
    if (stops.length > 1) p.set("waypoints", stops.slice(0, -1).map(point).join(";"));
    return `https://mapy.com/fnc/v1/route?${p}`;
  }

  globalThis.AlecoRound = { MAX, order, length, googleUrl, mapyUrl };
})();
