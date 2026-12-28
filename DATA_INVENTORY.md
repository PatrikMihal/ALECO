# Data inventory: ALECO

What is on the map, where it comes from, what was checked by hand and what is still missing, as of 26 December 2026. How to run and refresh everything is in `README.md`. Every build writes the current counts and each filtering decision into `data/out/report.md`; the [district pages](https://patrikmihal.github.io/ALECO/okres/) show the current places to everyone.

## The public map

**1,408 places in all 8 regions, 181 of them certified organic producers, 379 with their sales verified by hand.**

| Region | Places | Certified organic | Verified sales |
|---|---:|---:|---:|
| Bratislavský | 233 | 10 | 80 |
| Prešovský | 178 | 36 | 29 |
| Žilinský | 176 | 19 | 70 |
| Trnavský | 172 | 18 | 47 |
| Trenčiansky | 169 | 10 | 42 |
| Banskobystrický | 163 | 37 | 33 |
| Nitriansky | 161 | 31 | 45 |
| Košický | 156 | 20 | 33 |

| Kind | Places | Certified organic | Verified sales |
|---|---:|---:|---:|
| Bakeries | 551 | 2 | 91 |
| Farms and farm shops | 274 | 130 | 110 |
| Markets | 155 | 0 | 3 |
| Wineries | 146 | 19 | 76 |
| Dairies and cheese shops | 72 | 0 | 33 |
| Vending machines | 69 | 1 | 13 |
| Salaše | 42 | 0 | 12 |
| Other producers | 31 | 29 | 17 |
| Beekeepers and honey | 29 | 0 | 13 |
| Butchers | 15 | 0 | 4 |
| Organic shops | 11 | 0 | 4 |
| Greengrocers | 9 | 0 | 1 |
| Delis | 4 | 0 | 2 |

A phone number is known for 467 places, a website for 496, opening hours for 607; 566 have none of the three.

## Checked by hand

Each result stands in `data/checks/` with its source and date.

| When | What | Result |
|---|---|---|
| Nov 2026 | Certified producers looked up online, websites tested, places mapped twice | 14 verified as sellers, 28 taken off (wholesale or not local food), 54 dead or parked links removed, 34 double entries removed |
| Nov 2026 | Places closed for good, chains and big food companies | Taken off the map. Local bakery chains, local firms and big farms stay |
| Dec 2026 | All websites on the map tested again | 373 tested, 26 dead: the domain is gone, or somebody else has it now, such as a casino |
| Dec 2026 | Websites of the farms, wineries, salaše, dairies and food makers read | What they sell, how and when, with the page as source |
| Dec 2026 | 295 places without any contact and 144 certified producers looked up one by one | 379 places are verified by now; closed shops, chains, wholesalers and double entries went off the map |
| Dec 2026 | Register of the food inspectors: 3,769 farming and food companies asked | 64 shops and vending machines added, 11 places on the map confirmed |
| Dec 2026 | Shops that the makers list on their own websites | 49 added that no other source has |

"Verified" means that the producer's own website, or another named source, says that people can buy there. 246 places were looked up without a clear answer; they stay on the map without the mark, and the note in `places_checks.csv` says what is missing.

## Sources

| Source | What we use | Quality | Licence |
|---|---|---|---|
| **OpenStreetMap** (Geofabrik extract, monthly) | Farm shops, salaše, wineries, beekeepers, vending machines, markets, bakeries, cheese and organic shops, with hours, phone and web where mapped | Exact position; contacts on about a third | ODbL |
| **OSM boundaries** (same extract) | Region, district and municipality of every place | Exact | ODbL |
| **EU TRACES organic certificates** | Certificate, activities, product categories, end date; from the certificate itself the product list and sometimes the farm's address | Official proof of "bio"; the address is often an office | European Commission reuse policy |
| **Producers' own websites** | What they sell, how and when, and shops that no other source has | Read by hand, each fact with its link | Facts only, no copied texts |
| **Register of the State Veterinary and Food Administration** (svps.sk) | Shops and vending machines of companies and cooperatives, day of the last inspection | Official; often only the street or the village is known | Public register |
| **GeoNames** | Village and postcode coordinates | Village centre | CC BY 4.0 |
| **Nominatim and OSM house numbers** | Streets and houses of certificate addresses | Good when the address has a street | ODbL |
| **RPO company register** | Private outreach list only | Noisy (self-declared activity codes) | CC BY 4.0 |

## What stays off the map

- **OpenStreetMap:** ordinary butchers and greengrocers, retail chains, franchises and big food companies with their outlets, delis and health-food shops that don't say farm, bio or local, retail wine shops, distilling services, petting zoos, ranch restaurants, tree nurseries, and places without a name.
- **Organic certificates:** producers of crops or animals for processors, importers, traders, industrial processors, offices in a city, sole traders (GDPR), and companies whose certificate names no food.
- **Food inspectors' register:** private persons, places without an inspection since the start of 2025, ordinary butchers, big food companies and their outlets, delivery vans, fairs and Christmas carp stalls.

`data/out/report.md` counts every such decision, `data/out/organic_review.csv` names the certified companies with the reason.

## Files

| File | Public? | Contents |
|---|---|---|
| `site/data/places.geojson`, `site/data/places.csv` | Yes (ODbL) | The map data |
| `site/data/kraje.geojson` | Yes (ODbL) | Region outlines |
| `site/data/moved.json` | Yes | Old links to places that merged with another one |
| `data/checks/places_checks.csv` | Yes | Hand checks per place: status, how they sell, website, phone, hours, source, date |
| `data/checks/added_places.csv` | Yes | Places no other source has, each with its source |
| `data/checks/notes_en.csv` | Yes | The English text of every note about how a place sells |
| `data/checks/websites.csv`, `web_discovery.csv`, `certificates.csv` | Yes | Tests of the websites, search for producers' websites, corrected certificates |
| `data/out/report.md`, `refresh.md` | Internal | Counts and filtering decisions; what the last refresh changed |
| `data/out/organic_review.csv`, `food_register.csv` | Internal | Certified companies with the decision; the inspectors' register as a list of hints |
| `data/out/outreach_slovakia.csv` | **Private, GDPR** | Sole traders who make food, producers with an office address, candidates from the company register |
| `data/raw/`, `~/.cache/aleco` | Not committed | Downloads and caches (map extract, certificates, address search) |

## Not used yet

| Source | Why it matters | Status |
|---|---|---|
| Farmers registered for direct sale ("predaj z dvora", ŠVPS) | Exactly the farmers who may sell from the yard | The public register has only some of them. An information request (act 211/2000) is prepared; private persons would join only if they agree |
| Register of winemakers (ÚKSÚP) | Every registered winemaker | The portal requires a login; ask for open access |
| Regional product labels ("Regionálny produkt …") | Local producers chosen by the regions | Each region publishes its own list |
| Ekotrend Slovakia members | Organic farmers who are already organised | Partnership |
| Google Maps | Hours, reviews | Never: its terms forbid automated use, and its content must not get into open data |

## Known gaps

- **A certificate or a registration is no proof of direct sales.** The card says what is known; only checked places carry the "overené" mark.
- **Farm shops are rare in OpenStreetMap.** Reports from visitors and the farmers' page matter more than another data source.
- **43 places have no exact spot**, because the address names only a street or a village. They are drawn lighter and the card says so.
- **566 places have no phone, website or opening hours**, mostly bakeries and markets. Around a town they stand at the end of the list.
- **Bakeries are 39% of all places.** They are local, but they would crowd out the farms without that order.
- **Sole traders are never published from registers**; they appear only after they agree.
