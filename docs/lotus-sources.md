# Extra sources for Lotus Elise hunting (NL, BE, DE, UK)

Research date: December 2026. These sources are not on the list already covered by other modules
(AutoScout24, Marktplaats, 2dehands, Mobile.de, Gaspedaal, AutoTrack, Classic Trader, Car & Classic,
Classic Driver, PistonHeads, Collecting Cars).

## Main findings

- **There is no "Lotus Approved" used-car portal in Europe.** lotuscars.com has a page that explains
  approved used cars, and an "available cars" locator that lists only new stock (Emira, Eletre,
  Emeya, Evija). In the UK, "Lotus approved used" cars show up on AA Cars and AutoTrader UK. That
  stock is only current models: the AA page had 6 cars and no Elise. An official source would
  find almost no Elises, so it was not built.
- **Dutch and Belgian Lotus dealers advertise on the big portals.** The Dutch network is Lotus
  Houten, where Van der Kooi Sportscars stays as the service partner and sells used Lotus cars, plus
  Lotus Amstelveen and Lotus Veghel, both run by Hedin Automotive. Van der Kooi Sportscars and Lotus
  Knokke (BE) both list their used stock on AutoScout24, so a module for each dealer site would
  mostly duplicate AutoScout24, Gaspedaal and Marktplaats.
- **UK specialists (Bell & Colvill, Paul Matty, and others) advertise on AutoTrader UK,
  PistonHeads and Car & Classic.** The biggest remaining gap in the UK is AutoTrader UK, plus the
  private club market (SELOC).
- **Privately sold Elises are the real gap:** Kleinanzeigen.de in DE, SELOC in the UK, and
  leboncoin in FR. In France, leboncoin and La Centrale cannot be scraped directly, but AutoUncle
  France aggregates their ads.

## Ranked table

Rank = value for an Elise hunter × feasibility. "Elise stock" counts are what was visible during
research (dates vary, Oct to Dec 2026).

| # | Site | Country | Type | Approx Elise stock | Data access | Feasibility | Notes |
|---|------|---------|------|--------------------|-------------|-------------|-------|
| 1 | **Kleinanzeigen.de** (`kleinanzeigen`, implemented) | DE | Classifieds (many private sellers) | 23 Elise ads in the cars category | Server-rendered HTML, `article[data-adid]` cards; search form `/s-suchanfrage.html?keywords=…&categoryId=216&sortingField=SORTING_DATE` | High (no bot check seen) | Private Elises that never reach mobile.de. No make/model filter, so it uses free text plus `matches_text`. Fuel and gearbox are not on the cards. |
| 2 | **AutoUncle** (`autouncle`, implemented) | GB, FR, NL, DE, CH | Aggregator | UK 66, NL 29 | schema.org JSON-LD `ItemList` on unfiltered make/model pages, `?page=N` | High (structure confirmed from a real saved page) | Adds UK dealer stock (Cazoo, formerly Motors.co.uk, and dealer sites) and French ads from La Centrale and leboncoin, which block scrapers directly. Overlaps with AutoScout24 and Marktplaats in NL/DE. Filtered pages drop the JSON-LD, so the tracker filters afterwards. |
| 3 | **SELOC Classifieds** (`seloc`, implemented) | GB (some EU sellers) | Club classifieds | About 112 adverts across all sections, with a handful of Elise/Exige cars at any time | WordPress/ClassiPress HTML, Cars section `/ads/?seloc_category=cars`. The RSS feed has no prices and mixes in parts. | Medium (the theme's HTML could not be inspected, so the parser does not rely on class names) | The UK Elise owners' club, with many private S1/S2 cars. Titles often leave out "Lotus", which the module handles. |
| 4 | AutoTrader UK | GB | Marketplace (all UK dealers, incl. Lotus retailers) | Largest UK Lotus stock. The Exige page alone showed 26 cars; no Elise count was visible. | Internal GraphQL gateway (`/at-gateway`); robots.txt disallows search pages | Low to medium (strong anti-bot, unofficial API, could not verify) | Most valuable source not built. Needs curl_cffi and a reverse-engineered GraphQL query. Part of its dealer stock also reaches AutoUncle UK. |
| 5 | leboncoin.fr | FR | Classifieds | Unknown (blocked) | Next.js JSON, behind DataDome; robots.txt disallows | Very low | Partly reachable through AutoUncle France. |
| 6 | La Centrale / L'argus occasion | FR | Marketplace | Several Elise ads seen in search results | La Centrale is behind DataDome. occasion.largus.fr is HTML (not checked). | Low (La Centrale), medium (L'argus) | Mostly reachable through AutoUncle France. |
| 7 | Autowereld.nl | NL | Aggregator / dealer portal | Unknown (fetch refused) | Has an **RSS feed for each make/model**: `https://www.autowereld.nl/rss/lotus/elise/` | Medium (the site refused our fetcher) | Mostly NL dealer stock that is already on Gaspedaal and AutoScout24. The RSS feed would make it cheap to add later. |
| 8 | viaBOVAG.nl | NL | BOVAG dealer portal | A few Elise ads seen | HTML (not checked) | Medium | Same stock as Gaspedaal and AutoScout24. Low added value. |
| 9 | Racecarsdirect.com | GB/EU | Race and track car classifieds | A few (Elise S1 race car, Elise 250 Cup R) | HTML | Medium | Niche: Elises for track or race use. |
| 10 | Luxauto.lu, Moniteur Automobile / Autogids.be | LU, BE | Marketplaces | One or two Elises seen (e.g. a Belgian S3 Cup 250) | HTML (not checked) | Medium | Belgian dealers also list on AutoScout24 and 2dehands. Low added value. |
| 11 | 12gebrauchtwagen.de, auto.de, AutoBild Gebrauchtwagen | DE | Aggregators | 35 (12gebrauchtwagen) | HTML | Medium | Mostly re-lists mobile.de and AutoScout24. |
| 12 | AA Cars "Lotus approved used" / lotuscars.com available cars | GB / EU | Official or approved stock | 0 Elise (6 approved cars in total, all current models) | HTML / JavaScript app | n/a | Not worth building for Elise. |
| 13 | Official dealers: Lotus Houten / Van der Kooi Sportscars, Lotus Amstelveen, Lotus Veghel (NL); Lotus Knokke (BE) | NL, BE | Dealer | Small, a few used Lotus | Their stock is on AutoScout24 | n/a | Already covered by AutoScout24, Gaspedaal and Marktplaats. |
| 14 | LotusTalk classifieds, Club Lotus UK, Elise Community (DE), Lotus Club Nederland | various | Club forums | Few EU cars | Forum software, often behind a login | Low | No public classified listing was found for Lotus Club Nederland. LotusTalk is mostly US. |

## Implemented modules

- `sources/kleinanzeigen.py`: KIND `marketplace`, COUNTRIES `["DE"]`.
- `sources/autouncle.py`: KIND `aggregator`, COUNTRIES `["GB", "FR", "NL", "DE", "CH"]`. Only country
  sites whose URL paths were seen live are included. IT, ES and AT could be added once their
  "used cars" path segment is confirmed.
- `sources/seloc.py`: KIND `classic` (club classifieds), COUNTRIES `["GB"]`, prices in GBP (or EUR
  when the seller writes €).

## Additional automatic checks for the Elise

These sources can be selected in the car's site settings. Keep a site selected even when it returns zero matches. Each scan tries it again. The standard country and budget filters still apply. The feed and first-page checks below provide partial coverage.

| Country | Source | Coverage |
| --- | --- | --- |
| NL | [AutoWereld](https://www.autowereld.nl/rss/lotus/elise/) | Make/model RSS feed, priced listings |
| NL | [viaBOVAG](https://www.viabovag.nl/auto/merk-lotus/model-elise/occasion) | First page of dealer search |
| GB | [LotusForSale](https://www.lotusforsale.com/ad-category/cars/elise/) | Elise category, GBP adverts |
| GB | [Allon White](https://www.allonwhite.co.uk/cars-for-sale/) | Dealer inventory |
| GB | [Hilton & Moss](https://www.hiltonandmoss.com/sales/stock) | Dealer inventory |
| GB | [Hofmann's](https://hofmanns.co.uk/car-sales/lotus/) | Lotus dealer inventory |

A blocked or unreadable page can still need a manual check. Open Sites and follow a linked name to view the original search. Those links do not import ads or apply dashboard filters. A successful scan is still needed for tracking prices.

## December 2026 coverage update

The saved Elise search includes [Youcar](https://www.youcar.be/fr/buy/lotus/elise), [ParuVendu](https://www.paruvendu.fr/a/voiture-occasion/lotus/elise/), [Luxauto](https://www.luxauto.lu/fr/vente/voiture/lotus/elise) and [UK Sports Cars](https://www.uksportscars.com/sales/lotus-elise-sales/). These collectors read the first page of priced Elise adverts. AutoTrack uses its Lotus inventory and filters by model. AutoWereld uses the RSS feed.

AutoUncle France may include Leboncoin adverts. The number of matching Leboncoin ads is unknown. Direct automated collection requires prior permission under [Leboncoin’s terms](https://www.leboncoin.fr/dc/cgu).

The dashboard groups likely duplicates across sites after filtering by series. Matches need the same country, year, distance, price and currency, with no conflicting series. Choose **Show all ads** to see each record separately. The source count and market statistics still count individual ads. A matching ad never supplies a series tag to another listing.

## December 2026: 31 more sources in the EU and UK

First check from GitHub Actions on 19 December 2026, for the saved Elise search. Numbers change daily.

| Source | Country | Type | First check |
| --- | --- | --- | --- |
| L’argus (`largus`) | FR | Aggregator | 56 Elises |
| LesAnciennes (`lesanciennes`) | FR and neighbours | Classics | 13 Elises |
| Coches.net (`cochesnet`) | ES | Marketplace | 12 Elises |
| Automobile.it (`automobileit`) | IT | Marketplace | 7 Elises |
| Lotus-Forum.de (`lotusforumde`) | DE | Forum | 4 Elises, at most 8 recent threads per scan |
| Club Lotus (`clublotus`), Club Lotus France (`clublotusfr`) | GB, FR | Clubs | 2 Elises each |
| Mobile.bg (`mobilebg`) | BG | Marketplace | 1 Elise |
| Route 66 Auctions (`route66auctions`) | BE | Auction | 2 live lots. Ended auctions show no result. |
| Iconic Auctioneers (`iconicauctioneers`) | GB | Auction | 3 results. Online timed sales are not read. |
| Anglia Car Auctions (`angliacarauctions`) | GB | Auction | 1 result. Classic sales only. |
| Brightwells (`brightwells`) | GB | Auction | Works, no Elise |
| Otomoto, Standvirtual, Autovit, DBA, Bilweb, Autobazar.EU | PL, PT, RO, DK, SE, SK | Marketplaces | Work, no Elise |
| LotusElan.net (`lotuselan`) | GB | Forum | Elan only, so nothing for the Elise search |
| eBay (`ebay`) | GB, DE, FR, IT, ES, NL, BE, AT, CH, IE, PL; LU via FR, PT via ES, DK, SE, HU, RO, BG, SK, SI, EE, LT via DE | Marketplace and auction | Works with a free API key (one covers all), searched twice a day. On 24 December 2026: 36 Elises in GB, none in the other ten countries then searched |
| Wallapop, DoneDeal, Bilbasen, Auto24, Autoplius, Avto.net, Használtautó | ES, IE, DK, EE, LT, SI, HU | Marketplaces | Refuse GitHub's servers |
| Mathewsons, Historics, Manor Park Classics, H&H Classics | GB | Auctions | Show a bot check to GitHub's servers |

A refused site is tried once per scan and starts working by itself if it lets the collector in.
These sources get ordinary requests with a common browser User-Agent. The tracker does not solve or get around bot checks.

Not built, because the site's own rules do not allow it:

- **Subito.it**: its robots.txt forbids automatic access without permission.
- **Nettiauto.com**: its robots.txt reserves all rights against extracting content without written consent.
- **Racecarsdirect.com**: its robots.txt closes the search page, and the open pages cannot be filtered by make.
- **AutoTrader UK** and **leboncoin.fr**: see the ranked table above.

### Refused sites, checked 23 December 2026

| Site | Finding |
| --- | --- |
| LotusForSale | Reads 6 priced Elises when the tracker identifies itself. Some GitHub servers are still refused. |
| Classic Driver | Offers a [public API](https://www.classicdriver.com/llms.txt), but its Cloudflare check stops most scans from GitHub. An honest User-Agent does not help. |
| Car & Classic | Its [terms](https://uploads.carandclassic.com/documents/2025-01-21/terms-and-conditions.pdf) (3.1.7) forbid automated access. Written authorisation is possible (10.4.2). |
| Bilbasen | Its [terms](https://www.bilbasen.dk/brugeraftale) forbid automated access without written approval. |
| Wallapop | Its [terms](https://about.wallapop.com/en/legal-terms-and-conditions/) (3.1.2) forbid bots and extraction without consent. |
| DoneDeal | Its [API](https://hello.donedeal.ie/hc/en-us/articles/42060430206737-DoneDeal-API-Usage-Policy) is only for a dealer's own website. |
| mobile.de | Refused directly. Some of its ads arrive through AutoUncle when AutoUncle Germany answers. |
| Auto24, Autoplius, Avto.net, Használtautó | No official feed or API found. |
| H&H Classics, Historics, Manor Park Classics, Mathewsons | No official feed or API found. |

**Vertar** (`vertar`, GB dealer marketplace) is read through its public connection for apps, not its web pages, because its terms forbid scraping. Reserved and price-on-request cars are left out. First live check on 24 December 2026: 28 Exiges and 41 Elises.

**Leparking** (`leparking`, [leparking.fr](https://www.leparking.fr), French aggregator) is read twice a day. The owner reports that Leparking gave permission to search it for this tracker on 24 December 2026. Only search pages are read, never the paths its robots.txt disallows, and a bot check shows as Blocked. Prices outside the euro area are converted to euros by Leparking. Ads older than 365 days are left out, and a car repeated from several sites is kept once.

### Sites behind Leparking, checked 25 December 2026

Leparking's 932 Elise and Exige adverts named 85 source sites. 27 of those names were already searched directly.
Ten more were added. Numbers are from the first live check.

| Source | Country | Elise | Exige | Limits |
| --- | --- | --- | --- | --- |
| Annonces-Automobile (`annoncesauto`) | FR, some BE | 19 | 10 | |
| Autocadre (`autocadre`) | FR, some BE | 18 | 9 | Same dealer stock as Annonces-Automobile. One page per model. |
| PKW.de (`pkw`) | DE | 9 | 3 | Only the adverts on the model page. It stated 10 Elises and showed 9. |
| Petitesannonces.ch (`petitesannonces`) | CH | 6 | 0 | Lotus only |
| AA Cars (`aacars`) | GB | 3 | 2 | Its robots.txt closes the advert pages, so they are only linked to. |
| Simplicicar (`simplicicar`) | FR | 1 | 3 | Lotus only |
| AutoEasy (`autoeasy`) | FR | 1 | 0 | |
| CarJager (`carjager`) | FR | 0 | 1 | Sold cars and auction lots are skipped. The list does not state the car's country. |
| Veitura (`veitura`) | FR | 1 | 0 | |
| Premier GT (`premiergt`) | GB | 0 | 1 | |

81 of these 87 adverts joined a car that the tracker already showed. The gain is a direct link to the seller's own site and an
hourly check instead of Leparking's two a day.

Not built:

| Reason | Sites |
| --- | --- |
| Their terms forbid automated reading, or taking or storing their data, without consent | CarGurus UK, Cazoo, Gumtree, Drive.co.uk, Gebrauchtwagen.at, Autokopen.nl, Okasie.be, Quattroruote, Autosupermarket.it, Automoto.it, Milanuncios, WoowMotors, Carsup, Biltorvet.dk, Sprzedajemy.pl. Subito.it, leboncoin.fr and AutoTrader UK: see above. |
| They show a bot check or refuse the request | AutoScout24.ch, Tutti.ch, Bakeca.it, Car24.bg, Autolina.ch, Willhaben, Blocket, Bytbil, Autocasion, Gocar.be, MyCar.lu, Klassikermarkedet.dk. La Centrale: see above. |
| Their robots.txt closes the search pages, or reserves the rights | OldCar24, Anibis.ch, Motorlegend |
| Their terms could not be read, so permission is unknown | MotorsportMarkt.de, Exchange and Mart |
| No page that lists a make without running scripts, or none that loads | Transakauto, CapCar, Mecanicus, Ewigo, ViaAutomobile, Carmarket.ch, Galleriauto.it |
| On Leparking only adverts older than a year or without a price | Ricardo.ch, Friday-Ad (its terms also allow links to the home page only) |

The Lotus cars of the sites that were not built still arrive through Leparking.

Checked again on 30 December 2026: 945 adverts from 87 source sites, two of them new.

- **Redline Specialist Cars** (`redline`, GB dealer) was added. It is read through the public address its own stock page
  uses. First live check: 1 Elise, no Exige.
- **ClassicNumber** (classicnumber.com, FR) was not built. Its [terms](https://www.classicnumber.com/mentions-legales.php)
  forbid using its data to create or add to a database. Its page listed 8 Elises and 4 Exiges.

### Auction lots

Auction modules build rows with `make_lot()` from `sources/_site.py`. `sale_state` is `upcoming`, `live`, `available`
(unsold, still offered) or `sold`. `price_type` says whether the price is a `bid`, the low `estimate` or the `sold` price.
A lot can have no price. Past results of the last 365 days stay in the data and are read in full about once a day.

## Supplemental Elise scans

GitHub Actions runs **Refresh supplemental listings** hourly at 41 minutes past
the hour on a Linux runner.
You can also start it from the Actions tab. It reads the current watches from
the data branch, runs `python supplement.py --github` and publishes only
`supplement.json`. **Collect listings** imports the feed on its next normal
scan. Full scans also check Car & Classic, Classic Driver and LotusForSale
directly when enabled. Fresh results take precedence over a saved snapshot.
Neither workflow requires a personal computer to stay online.

The scan checks Car & Classic, Classic Driver and, when the UK is selected,
LotusForSale. For Germany it imports only AutoUncle cards whose outbound link
identifies both mobile.de and the same vehicle. This covers a subset of mobile.de.
AutoUncle IDs are retained so the same ad keeps one price history.

The job follows source and country selections and skips manual-only watches.
Check the **Refresh selected sources** step for counts and warnings. A successful
run can still have blocked sources. Each failed source keeps its last successful
timestamp. The collector reapplies dashboard filters and ignores snapshots older
than 36 hours. Expired or missing entries fall back to normal collection. Failed
scans cannot mark listings sold.

For an optional local scan, install the project dependencies, fetch the current
data branch with `git fetch origin data`, then run `python supplement.py`. Publish
only the resulting `data/supplement.json` as `supplement.json` on the data branch.
