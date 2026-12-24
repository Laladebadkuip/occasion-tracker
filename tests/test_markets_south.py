"""Offline tests for the Italian, Spanish, French and eBay sources. Fixtures are trimmed copies of real markup."""
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from unittest.mock import MagicMock, patch

import server
import sources
from sources import automobileit, cochesnet, ebay, largus, wallapop
from sources.base import SearchResult, make_listing
from sources._site import BlockedError, FetchError, LayoutError

ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


def patched(module, pages):
    """Patch the module's fetch to return the given pages in turn."""
    return patch.object(module, "fetch", side_effect=list(pages) if isinstance(pages, list) else None,
                        return_value=pages if not isinstance(pages, list) else None)


def never_asked(test, module, name="fetch"):
    with patch.object(module, name) as request:
        test.assertEqual(module.search(ELISE, ["DE", "NL"], 5).listings, [])
        request.assert_not_called()


# ---- Automobile.it ---------------------------------------------------------------------------------------------------
def at_card(ident, title, **extra):
    row = {"id": ident, "title": title, "formattedPrice": "€ 23.490", "location": "Ozzano dell'Emilia (BO)",
           "url": f"/ozzano-emilia-lotus-elise-s1/{ident}", "rental": False, "sellerType": "DEALER", "adStatus": "ACTIVE",
           "dealerName": "MAD GROUP S.R.L.", "shortDescription": "[Rif. 23863261] LOTUS ELISE S1 CARBON LOOK",
           "pictures": [{"sizes": {"BIG": {"href": "https://media-ys.automobile.it/api/v1/am-ad/images/098a?rule=ad-568.jpeg"}}}],
           "details": {"registration": "Ottobre 1999", "fuelEmissions": "Benzina - Euro 2", "formattedKm": "109.000 km",
                       "formattedPower": "122 CV (90 KW)", "shift": "Manuale"}}
    row.update(extra)
    return row


def at_page(cards, number=1, pages=1, total=None):
    data = {"props": {"pageProps": {"apiResults": {"result": {
        "page": {"number": number, "size": 20, "totalElements": len(cards) if total is None else total, "totalPages": pages},
        "resultList": cards}}}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


class AutomobileItTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        cards = [at_card(184043158, "LOTUS Elise S1 CARBON LOOK!!"), at_card(2, "Lotus Exige S"),
                 at_card(3, "Lotus Elise a noleggio", rental=True), at_card(4, "Lotus Elise", adStatus="SOLD"),
                 at_card(5, "Lotus Elise", sellerType="PRIVATE", formattedPrice="")]
        with patched(automobileit, at_page(cards)) as request:
            found = automobileit.search(ELISE, ["IT"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"automobileit:184043158", "automobileit:5"})
        r = rows["automobileit:184043158"]
        self.assertEqual((r["price"], r["currency"], r["year"], r["mileage"], r["fuel"], r["gear"]),
                         (23490, "EUR", 1999, 109000, "Benzina", "Manuale"))
        self.assertEqual((r["power"], r["city"], r["seller"], r["country"]), ("122 CV (90 kW)", "Ozzano dell'Emilia", "MAD GROUP S.R.L.", "IT"))
        self.assertEqual(r["url"], "https://www.automobile.it/ozzano-emilia-lotus-elise-s1/184043158")
        self.assertTrue(r["image"].endswith("ad-568.jpeg"))
        self.assertEqual((rows["automobileit:5"]["seller"], rows["automobileit:5"]["price"]), ("", None))
        self.assertTrue(found.complete)
        request.assert_called_once()
        self.assertEqual(request.call_args[0][0], "https://www.automobile.it/lotus-elise")

    def test_follows_pages_until_the_last(self):
        pages = [at_page([at_card(1, "Lotus Elise")], 1, 2, 2), at_page([at_card(2, "Lotus Elise")], 2, 2, 2)]
        with patched(automobileit, pages) as request, patch.object(automobileit, "polite_sleep"):
            found = automobileit.search(ELISE, ["IT"], 20)
        self.assertEqual(len(found.listings), 2)
        self.assertTrue(found.complete)
        self.assertEqual(request.call_args[0][0], "https://www.automobile.it/lotus-elise?p=2")
        with patched(automobileit, pages) as request, patch.object(automobileit, "polite_sleep"):
            self.assertFalse(automobileit.search(ELISE, ["IT"], 1).complete)

    def test_unrecognised_page_and_other_countries(self):
        with patched(automobileit, "<html>nothing here</html>"):
            with self.assertRaises(LayoutError):
                automobileit.search(ELISE, ["IT"], 1)
        with patched(automobileit, at_page([], total=0)):
            self.assertEqual(automobileit.search(ELISE, ["IT"], 1).listings, [])
        never_asked(self, automobileit)


# ---- Wallapop --------------------------------------------------------------------------------------------------------
def wp_item(ident, title, **extra):
    row = {"id": ident, "title": title, "description": "Lotus Elise S2, año 2002, cambio manual.", "price": 25000,
           "currency": "EUR", "slugId": f"lotus-elise-2002-{ident}", "sold": False, "reserved": False,
           "itemCar": {"engineLabel": "Gasolina", "gearboxLabel": "Manual", "horsePowerLabel": "122 caballos",
                       "year": "2002", "km": "115.000 km"},
           "images": [{"smallUrl": "https://cdn.wallapop.com/images/10420/m0/uj/__/c10420p1/i6909295153.jpg?pictureSize=W320"}],
           "seller": {"userName": "Sergi  R."}}
    row.update(extra)
    return row


def wp_page(items, count=None):
    data = {"props": {"pageProps": {"seoLandingData": {"header": {"numResults": str(len(items) if count is None else count)},
                                                       "items": items}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'


class WallapopTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        items = [wp_item(1331680534, "Lotus Elise 2002"), wp_item(2, "Mazda MX-5 2002"), wp_item(3, "Lotus Elise 2001", sold=True),
                 wp_item(4, "Lotus Elise 2004", reserved=True), wp_item(5, "Lotus Exige 2014")]
        with patched(wallapop, wp_page(items)) as request:
            found = wallapop.search(ELISE, ["ES"], 3)
        self.assertEqual(len(found.listings), 1)
        r = found.listings[0]
        self.assertEqual((r["id"], r["price"], r["year"], r["mileage"], r["fuel"], r["gear"], r["power"], r["seller"]),
                         ("wallapop:1331680534", 25000, 2002, 115000, "Gasolina", "Manual", "122 hp", ""))
        self.assertEqual(r["url"], "https://es.wallapop.com/item/lotus-elise-2002-1331680534")
        self.assertTrue(r["image"].endswith("W640"))
        self.assertFalse(found.complete)
        self.assertEqual(request.call_args[0][0], "https://es.wallapop.com/coches-segunda-mano/lotus-elise")

    def test_unrecognised_page_and_other_countries(self):
        with patched(wallapop, "<html>nothing</html>"):
            with self.assertRaises(LayoutError):
                wallapop.search(ELISE, ["ES"], 1)
        with patched(wallapop, wp_page([])):
            self.assertEqual(wallapop.search(ELISE, ["ES"], 1).listings, [])
        never_asked(self, wallapop)


# ---- coches.net ------------------------------------------------------------------------------------------------------
def cn_row(ident, title, **extra):
    row = {"id": str(ident), "title": title, "price": 39989, "km": 57000, "year": 1998, "fuelType": "Gasolina", "hp": 160,
           "url": f"/lotus-elise-160-sport-2p-gasolina-1998-en-madrid-{ident}-covo.aspx", "isProfessional": True,
           "img": "https://pro.fastly.ccdn.es/pro/pro/vehicles/images/f1/f1897a3d", "publicationDate": "2026-12-01T18:53:20Z",
           "location": {"regionLiteral": "Madrid", "cityLiteral": "San Sebastián de los Reyes"},
           "seller": {"name": "COCHEADOR", "isProfessional": True}}
    row.update(extra)
    return row


def cn_page(items, pages=1, total=None):
    state = {"loaderData": {"0-100": {"initialResults": {"items": items, "totalPages": pages,
                                                         "totalResults": len(items) if total is None else total}}}}
    literal = json.dumps(json.dumps(state))[1:-1]  # the page writes JSON.parse("...") with escaped quotes
    return f'<script>window.__staticRouterHydrationData = JSON.parse("{literal}");</script>'


class CochesNetTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        items = [cn_row(72116992, "LOTUS Elise 160 Sport"), cn_row(2, "LOTUS Evora", year=2010),
                 cn_row(3, "LOTUS Elise 111R", isProfessional=False, seller={"name": None})]
        with patched(cochesnet, cn_page(items)) as request:
            found = cochesnet.search(ELISE, ["ES"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"cochesnet:72116992", "cochesnet:3"})
        r = rows["cochesnet:72116992"]
        self.assertEqual((r["price"], r["year"], r["mileage"], r["fuel"], r["power"], r["city"], r["seller"]),
                         (39989, 1998, 57000, "Gasolina", "160 hp", "San Sebastián de los Reyes", "COCHEADOR"))
        self.assertEqual(r["url"], "https://www.coches.net/lotus-elise-160-sport-2p-gasolina-1998-en-madrid-72116992-covo.aspx")
        self.assertTrue(r["image"].endswith("/800x600cut/"))
        self.assertIsNotNone(r["listed_at"])
        self.assertEqual(rows["cochesnet:3"]["seller"], "")
        self.assertTrue(found.complete)
        self.assertEqual(request.call_args[0][0], "https://www.coches.net/lotus/elise/segunda-mano/")

    def test_pages_stop_at_the_sixth(self):
        page = cn_page([cn_row(1, "LOTUS Elise")], pages=9)
        with patched(cochesnet, [page] * 6) as request, patch.object(cochesnet, "polite_sleep"):
            found = cochesnet.search(ELISE, ["ES"], 20)
        self.assertEqual(request.call_count, 6)
        self.assertEqual(request.call_args[0][0], "https://www.coches.net/lotus/elise/segunda-mano/?pg=6")
        self.assertFalse(found.complete)

    def test_unrecognised_page_block_and_other_countries(self):
        with patched(cochesnet, "<html>nothing</html>"):
            with self.assertRaises(LayoutError):
                cochesnet.search(ELISE, ["ES"], 1)
        with patch.object(cochesnet, "fetch", side_effect=BlockedError("Blocked by coches.net (HTTP 403)")):
            with self.assertRaises(BlockedError):
                cochesnet.search(ELISE, ["ES"], 1)
        never_asked(self, cochesnet)


# ---- L'argus ---------------------------------------------------------------------------------------------------------
def lg_card(ident, title, price="28 990 €", year="2002", km="72 300 km", date="19/12/2026"):
    return f"""<article class="bg-white border border-gray-200 rounded overflow-hidden hover:shadow-md">
  <div class="relative"><div class="relative aspect-[4/3]"><img src="https://assets2.largus.fr/2026/08/{ident}/small-lotus-elise-{ident}-0.webp" alt="{title}" width="451" height="341"></div>
  <div class="p-2.5"><h3 class="font-semibold text-sm"><a href="/auto/annonce-{ident}-lotus-elise-{year}-72300km" class="after:absolute">{title}</a></h3>
  <p class="text-base font-bold text-accent mt-1">{price}</p>
  <div class="mt-1 flex flex-wrap gap-x-2 text-xs text-gray-500"><span class="inline-flex"><svg></svg> {year}</span><span class="inline-flex"><svg></svg> {km}</span><span class="inline-flex"><svg></svg> Ess.</span><span class="inline-flex"><svg></svg> Man.</span></div>
  <p class="mt-1 text-xs text-gray-400 flex"><svg></svg> <span class="truncate">Méry-sur-Oise (Val-d'Oise)</span></p>
  <p class="mt-0.5 text-xs text-gray-300">{date}</p></div></div></article>"""


A, B, C = ("3caaa214-80ec-4104-a265-dff640f8f5cb", "345bf086-8e27-4c87-b36b-9a61dee23e8a", "d6e1064b-d315-41aa-9f67-1c8b7849d71a")


def lg_page(*cards, total=56):
    items = [{"@type": "ListItem", "position": 1, "name": "x", "url": f"https://occasion.largus.fr/auto/annonce-{A}-lotus-elise-2002-72300km",
              "image": f"https://assets2.largus.fr/2026/08/{A}/lotus-elise-{A}-0.jpg"}]
    ld = [{"@type": "ItemList", "numberOfItems": total, "itemListElement": items}]
    return f'<script type="application/ld+json">{json.dumps(ld)}</script><body>{"".join(cards)}</body>'


class LargusTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        page = lg_page(lg_card(A, "Lotus Elise 1.8 RaceTech 122cv - LHD Lightning Yellow"), lg_card(A, "Lotus Elise 1.8 RaceTech"),
                       lg_card(B, "Lotus Élise Sport 220 MK3", price="Prix NC"), lg_card(C, "Lotus Exige S"))
        with patched(largus, [page, "<p>Aucune annonce</p>"]), patch.object(largus, "polite_sleep"):
            found = largus.search(ELISE, ["FR"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {f"largus:{A}", f"largus:{B}"})
        r = rows[f"largus:{A}"]
        self.assertEqual((r["price"], r["year"], r["mileage"], r["fuel"], r["gear"], r["city"], r["country"]),
                         (28990, 2002, 72300, "Essence", "Manuelle", "Méry-sur-Oise", "FR"))
        self.assertEqual(r["url"], f"https://occasion.largus.fr/auto/annonce-{A}-lotus-elise-2002-72300km")
        self.assertTrue(r["image"].endswith("-0.jpg"))
        self.assertIsNotNone(r["listed_at"])
        self.assertIsNone(rows[f"largus:{B}"]["price"])
        self.assertTrue(found.complete)
        self.assertEqual(found.total, 56)

    def test_stops_after_max_pages_incomplete(self):
        with patched(largus, lg_page(lg_card(A, "Lotus Elise"))) as request:
            found = largus.search(ELISE, ["FR"], 1)
        self.assertFalse(found.complete)
        request.assert_called_once()
        self.assertEqual(request.call_args[0][0], "https://occasion.largus.fr/auto/lotus/elise/")

    def test_unrecognised_page_empty_page_and_other_countries(self):
        with patched(largus, "<html>nothing</html>"):
            with self.assertRaises(LayoutError):
                largus.search(ELISE, ["FR"], 1)
        with patched(largus, "<p>Aucune annonce</p>"):
            self.assertEqual(largus.search(ELISE, ["FR"], 1).listings, [])
        never_asked(self, largus)


# ---- eBay ---------------------------------------------------------------------------------------------------------
def eb_item(number, title, **extra):
    row = {"itemId": f"v1|{number}|0", "title": title, "price": {"value": "18995.0", "currency": "GBP"},
           "buyingOptions": ["FIXED_PRICE"], "itemWebUrl": f"https://www.ebay.co.uk/itm/{number}?hash=item1&amdata=x",
           "image": {"imageUrl": "https://i.ebayimg.com/images/g/abc/s-l1600.jpg"}, "itemCreationDate": "2026-12-10T09:30:00.000Z",
           "itemLocation": {"postalCode": "AB1***", "country": "GB"}, "seller": {"username": "someone42"}}
    row.update(extra)
    return row


class EbayTest(unittest.TestCase):
    def setUp(self):
        ebay._cache.update(token=None, until=0)
        patcher = patch.dict("os.environ", {"EBAY_CLIENT_ID": "id", "EBAY_CLIENT_SECRET": "secret"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def search(self, items, total=None):
        reply = json.dumps({"total": len(items) if total is None else total, "itemSummaries": items})
        with patch.object(ebay, "token", return_value="tok"), patch.object(ebay, "fetch", return_value=reply) as request:
            return ebay.search(ELISE, ["GB"], 1), request

    def test_fixed_price_auction_and_dropped_ones(self):
        auction = eb_item(2, "Lotus Elise S2 111S 2003", buyingOptions=["AUCTION"], currentBidPrice={"value": "7100.0", "currency": "GBP"},
                          itemEndDate="2026-12-21T19:00:00.000Z")
        found, request = self.search([eb_item(1, "Lotus Elise S1 1999 46,000 miles"), auction, eb_item(3, "Lotus Elise front bumper"),
                                      eb_item(4, "Lotus Elise 1:18 diecast model"), eb_item(5, "Lotus Exige S 2007")])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"ebay:1", "ebay:2"})
        fixed, bid = rows["ebay:1"], rows["ebay:2"]
        self.assertEqual((fixed["price"], fixed["currency"], fixed["year"], fixed["country"], fixed["seller"]),
                         (18995, "GBP", 1999, "GB", ""))
        self.assertEqual(fixed["url"], "https://www.ebay.co.uk/itm/1")
        self.assertFalse(fixed.get("auction"))
        self.assertEqual((bid["auction"], bid["sale_state"], bid["price_type"], bid["price"]), (1, "live", "bid", 7100))
        self.assertGreater(bid["sale_at"], 1.7e9)
        self.assertTrue(found.complete)
        url = request.call_args[0][0]
        self.assertIn("category_ids=9801", url)
        self.assertIn("q=Lotus+Elise", url)
        self.assertEqual(request.call_args[1]["headers"]["X-EBAY-C-MARKETPLACE-ID"], "EBAY_GB")
        self.assertEqual(fixed["mileage"], 74030)  # 46,000 miles, from the title

    def test_classified_adverts_are_asked_for_and_kept(self):
        found, request = self.search([eb_item(6, "Lotus Elise S2 2005", buyingOptions=["CLASSIFIED_AD"])])
        self.assertIn("CLASSIFIED_AD", request.call_args[0][0])
        self.assertEqual([(r["id"], r["price"]) for r in found.listings], [("ebay:6", 18995)])
        self.assertFalse(found.listings[0].get("auction"))

    def test_another_model_or_make_in_the_title(self):
        titles = ["2019 LOTUS ELISE S3 220 SPORT : AC exige", "2003 VAUXHALL VX220 TURBO : 14994 MILES lotus elise",
                  "Lotus Exige S, not an Elise", "Supercharged 2005 Lotus Elise S2 111R"]
        found, _ = self.search([eb_item(n, t) for n, t in enumerate(titles)])
        self.assertEqual({r["id"] for r in found.listings}, {"ebay:0", "ebay:3"})
        item = lambda make: {"localizedAspects": [{"name": "Manufacturer", "value": make}, {"name": "Drive Side", "value": "Right-Hand Drive"}]}
        found = self.run_search({"GB": [eb_item(1, "Lotus Elise 2004"), eb_item(2, "Lotus Elise replica 2004")]}, ["GB"], 3,
                                lambda i: item("Lotus" if "|1|" in i else "Westfield"))
        self.assertEqual([(r["id"], r["drive"]) for r in found.listings], [("ebay:1", "RHD")])

    def test_unrecognised_reply(self):
        with patch.object(ebay, "token", return_value="tok"), patch.object(ebay, "fetch", return_value='{"errors": []}'):
            with self.assertRaises(LayoutError):
                ebay.search(ELISE, ["GB"], 1)
        self.assertEqual(self.search([], 0)[0].listings, [])

    def run_search(self, ads, countries, max_pages=1, item=None, fail=None):
        """ads: {country: [search rows]}; item(id) gives a getItem reply; fail: {country: exception}."""
        self.requests = []

        def fetch(url, name, *, headers):
            country = headers["X-EBAY-C-MARKETPLACE-ID"][5:]
            self.requests.append((url, headers))
            if url.startswith(ebay.ITEM):
                return json.dumps(item(urllib.parse.unquote(url[len(ebay.ITEM):])))
            if country in (fail or {}):
                raise fail[country]
            rows = ads.get(country, [])
            return json.dumps({"total": len(rows), "itemSummaries": rows})

        with patch.object(ebay, "token", return_value="tok"), patch.object(ebay, "fetch", side_effect=fetch), \
                patch.object(ebay, "polite_sleep"), patch("builtins.print"):
            return ebay.search(ELISE, countries, max_pages)

    def detail_requests(self):
        return [r for r in self.requests if r[0].startswith(ebay.ITEM)]

    def test_each_country_asks_its_own_site(self):
        ads = {"GB": [eb_item(1, "Lotus Elise 2001")], "DE": [eb_item(2, "Lotus Elise 2002", itemLocation={"country": "DE"})],
               "BE": [eb_item(2, "Lotus Elise 2002")]}
        found = self.run_search(ads, ["GB", "DE", "BE"])
        self.assertEqual({r["id"]: r["country"] for r in found.listings}, {"ebay:1": "GB", "ebay:2": "DE"})  # no doubles
        self.assertEqual((found.total, found.complete, found.unavailable_countries), (3, True, ()))
        sent = {h["X-EBAY-C-MARKETPLACE-ID"]: (urllib.parse.parse_qs(urllib.parse.urlsplit(u).query), h["Accept-Language"])
                for u, h in self.requests}
        self.assertEqual({k: v[1] for k, v in sent.items()}, {"EBAY_GB": "en-GB", "EBAY_DE": "de-DE", "EBAY_BE": "nl-BE"})
        query = sent["EBAY_DE"][0]
        self.assertEqual(query["filter"], ["buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD},itemLocationCountry:DE"])
        self.assertEqual((query["category_ids"], query["fieldgroups"]), (["9801"], ["EXTENDED"]))
        self.assertEqual(set(ebay.LANGUAGES), {ebay.SITES.get(c, c) for c in ebay.COUNTRIES})

    def test_a_country_without_a_site_is_asked_on_a_neighbours(self):
        self.assertEqual(set(ebay.COUNTRIES), set(sources.COUNTRY_NAMES))
        for country, site, language in (("LU", "FR", "fr-FR"), ("PT", "ES", "es-ES"), ("LT", "DE", "de-DE")):
            ad = eb_item(1, "Lotus Elise 2002", price={"value": "20000", "currency": "EUR"}, itemLocation={"country": country})
            item = {"localizedAspects": [{"name": "Mileage", "value": "46,000"}]}
            reply = [json.dumps({"total": 1, "itemSummaries": [ad]}), json.dumps(item)]
            with patch.object(ebay, "token", return_value="tok"), patch.object(ebay, "fetch", side_effect=reply) as request:
                found = ebay.search(ELISE, [country], 2)
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.call_args_list[0][0][0]).query)
            self.assertTrue(query["filter"][0].endswith(",itemLocationCountry:" + country))
            for call in request.call_args_list:  # the search and the details
                headers = call[1]["headers"]
                self.assertEqual((headers["X-EBAY-C-MARKETPLACE-ID"], headers["Accept-Language"]), (f"EBAY_{site}", language))
            self.assertEqual(request.call_count, 2)
            row = found.listings[0]
            self.assertEqual((row["country"], row["currency"], row["mileage"]), (country, "EUR", 46000))  # km, not miles

    def test_one_failed_country_keeps_the_others(self):
        found = self.run_search({"GB": [eb_item(1, "Lotus Elise 2001")]}, ["GB", "DE"], fail={"DE": FetchError("down")})
        self.assertEqual([r["id"] for r in found.listings], ["ebay:1"])
        self.assertEqual((found.total, found.complete, found.unavailable_countries), (None, False, ("DE",)))

    def test_all_countries_failing_raises_the_first_error(self):
        with self.assertRaisesRegex(BlockedError, "first"):
            self.run_search({}, ["GB", "DE"], fail={"GB": BlockedError("first"), "DE": FetchError("second")})

    def test_a_capped_country_is_not_complete(self):
        reply = json.dumps({"total": 500, "itemSummaries": [eb_item(1, "Lotus Elise 2001")]})
        with patch.object(ebay, "token", return_value="tok"), patch.object(ebay, "fetch", return_value=reply):
            found = ebay.search(ELISE, ["GB"], 1)
        self.assertEqual((found.total, found.complete), (500, False))

    def test_details_give_mileage_in_km_and_localized_fields(self):
        cases = {  # country: (aspects, expected mileage)
            "GB": ([("Mileage", "46,000")], 74030),
            "IE": ([("Mileage", "46,000")], 46000),
            "DE": ([("Kilometerstand", "85.000 km")], 85000),
            "FR": ([("Kilométrage", "85 000")], 85000),
            "IT": ([("CHILOMETRI", "27k miles")], 43452),
            "ES": ([("Kilometraje", "10000 - 20000"), ("Color", "Rojo")], None),
            "NL": ([("Kilometerstand", "0")], None),
            "PL": ([("Przebieg (km)", "1500000"), ("Unheard of", "5")], None),
        }
        ads = {c: [eb_item(n, "Lotus Elise", itemLocation={"country": c})] for n, c in enumerate(cases)}
        countries = list(cases)

        def item(item_id):
            aspects = cases[countries[int(item_id.split("|")[1])]][0]
            return {"localizedAspects": [{"name": n, "value": v} for n, v in aspects]}

        found = self.run_search(ads, countries, max_pages=2, item=item)
        self.assertEqual({r["country"]: r["mileage"] for r in found.listings}, {c: v[1] for c, v in cases.items()})
        self.assertEqual(len(self.detail_requests()), len(cases))
        self.assertIn(ebay.ITEM + "v1%7C0%7C0", [u for u, _ in self.detail_requests()])
        self.assertEqual({h["X-EBAY-C-MARKETPLACE-ID"] for _, h in self.detail_requests()}, {f"EBAY_{c}" for c in cases})
        german = ebay.details({"localizedAspects": [{"name": n, "value": v} for n, v in (
            ("Erstzulassung", "05/2004"), ("Farbe", "Gelb"), ("Kraftstoffart", "Benzin"), ("Getriebe", "Schaltgetriebe"))]}, "DE")
        self.assertEqual(german, {"year": 2004, "color": "Gelb", "fuel": "Benzin", "gear": "Schaltgetriebe"})

    def test_quick_scan_reads_no_details(self):
        found = self.run_search({"GB": [eb_item(1, "Lotus Elise 2001")]}, ["GB"])
        self.assertEqual((self.detail_requests(), found.listings[0]["mileage"]), ([], None))

    def test_detail_cap_failure_and_call_limit(self):
        ads = {"GB": [eb_item(n, "Lotus Elise 2001") for n in range(50)],
               "DE": [eb_item(n, "Lotus Elise 2001", itemLocation={"country": "DE"}) for n in range(50, 100)]}
        found = self.run_search(ads, ["GB", "DE"], max_pages=2, item=lambda i: {})
        self.assertEqual((len(found.listings), len(self.detail_requests())), (100, ebay.MAX_DETAILS))
        for message, calls in (("eBay returned HTTP 404", 3), ("Blocked by eBay (HTTP 429)", 1)):
            def item(item_id):
                raise (BlockedError if "429" in message else FetchError)(message)

            found = self.run_search({"GB": ads["GB"][:3]}, ["GB"], max_pages=2, item=item)
            self.assertEqual((len(found.listings), len(self.detail_requests())), (3, calls))

    def test_title_mileage(self):
        for title, km in (("Lotus Elise 46,000 miles", 74030), ("Elise 27k miles", 43452), ("Elise 2004 85.000 km", 85000),
                          ("Elise 85 000 km", 85000), ("Elise 250 km/h", None), ("Elise S2 2004", None),
                          ("Elise new engine 500 miles ago", None)):
            self.assertEqual(ebay.title_mileage(title), km, title)

    def test_parts_and_wanted_ads_in_other_languages(self):
        dropped = ("Lotus Elise Felgen", "Lotus Elise Ersatzteile", "Lotus Elise jantes", "Lotus Elise paraurti",
                   "Lotus Elise llantas", "Lotus Elise onderdelen", "Lotus Elise części", "Lotus Elise Prospekt 2004",
                   "Lotus Elise Modellauto", "Suche Lotus Elise", "Recherche Lotus Elise 2003", "Cerco Lotus Elise",
                   "Busco Lotus Elise", "Gezocht: Lotus Elise", "Kupię Lotus Elise")
        kept = ("2004 Lotus Elise, neue Felgen", "Lotus Elise S2 neuer Besitzer gesucht", "Lotus Elise boîte manuelle",
                "Lotus Elise capote noire", "Suche neues Zuhause: Lotus Elise")
        rows = [eb_item(n, title) for n, title in enumerate(dropped + kept)]
        self.assertEqual([r["title"] for r in self.run_search({"GB": rows}, ["GB"]).listings], list(kept))

    def test_no_key_means_no_request(self):
        with patch.dict("os.environ", {"EBAY_CLIENT_ID": "", "EBAY_CLIENT_SECRET": ""}):
            with patch("urllib.request.urlopen") as opened, patch.object(ebay, "fetch") as request:
                with self.assertRaisesRegex(FetchError, "free API key"):
                    ebay.search(ELISE, ["GB"], 1)
                opened.assert_not_called()
                request.assert_not_called()

    def test_other_countries_make_no_request(self):
        with patch("urllib.request.urlopen") as opened:
            with patch.object(ebay, "fetch") as request:
                self.assertEqual(ebay.search(ELISE, ["NO", "US"], 5).listings, [])
            request.assert_not_called()
            opened.assert_not_called()

    def test_token_request_and_refusal(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"access_token": "abc", "expires_in": 7200}'
        with patch("urllib.request.urlopen", return_value=response) as opened:
            self.assertEqual(ebay.token(), "abc")
            self.assertEqual(ebay.token(), "abc")  # cached
        opened.assert_called_once()
        sent = opened.call_args[0][0]
        self.assertEqual(sent.full_url, "https://api.ebay.com/identity/v1/oauth2/token")
        self.assertIn(b"grant_type=client_credentials", sent.data)
        ebay._cache.update(token=None, until=0)
        error = urllib.error.HTTPError(ebay.TOKEN_URL, 401, "no", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(BlockedError) as caught:
                ebay.token()
        self.assertNotIn("secret", str(caught.exception))


class EbayPaceTest(unittest.TestCase):
    """server.refresh_car searches a source with EVERY that seldom."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (patch.object(server, "DB_PATH", folder.name + "/tracker.db"),
                        patch.dict(sources.SOURCES, {"ebay": ebay}, clear=True),
                        patch.object(server.elise_text, "refresh_hints"), patch.object(server.exterior, "refresh_photos")):
            patcher.start()
            self.addCleanup(patcher.stop)
        server.init_db()
        self.con = server.db()
        self.addCleanup(self.con.close)
        self.con.execute("INSERT INTO cars(id,make,model) VALUES(1,'Lotus','Elise')")
        ad = make_listing("ebay", 1, "https://www.ebay.co.uk/itm/1", "Lotus Elise", 20000, country="GB")
        self.ok = SearchResult([ad], 1, True)
        patcher = patch.object(ebay, "search", return_value=self.ok)
        self.search = patcher.start()
        self.addCleanup(patcher.stop)

    def scan(self, hours=0, full=True):
        car = server.car_dict(self.con.execute("SELECT * FROM cars").fetchone())
        with patch("time.time", return_value=1_800_000_000 + hours * 3600):
            return server.refresh_car(self.con, car, full)

    def status(self):
        return dict(self.con.execute("SELECT * FROM car_sources").fetchone())

    def active(self):
        return self.con.execute("SELECT active FROM listings").fetchone()[0]

    def snapshots(self):
        return self.con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def test_recent_success_is_skipped_until_due(self):
        self.assertTrue(self.scan())  # never searched: runs at once
        before = self.status()
        self.search.return_value = SearchResult([], 0, True)
        for hours in (1, 11.4):
            self.assertTrue(self.scan(hours))  # nothing attempted is not a failure
        self.assertTrue(self.scan(2, full=False))
        self.assertEqual((self.search.call_count, self.status(), self.active(), self.snapshots()), (1, before, 1, 1))
        self.scan(11.5)
        self.assertEqual((self.search.call_count, self.active(), self.status()["count"]), (2, 0, 0))

    def test_forced_and_deploy_scans_wait_too(self):
        self.scan()
        with patch("time.time", return_value=1_800_000_000 + 3600):
            server.refresh_all(force_full=True)  # raises if the skip counted as all sources failing
        self.assertEqual((self.search.call_count, self.active()), (1, 1))

    def test_failure_is_retried_on_the_next_full_scan(self):
        self.scan()
        self.search.side_effect = FetchError("down")
        self.assertFalse(self.scan(12))  # attempted and failed, as before
        self.assertTrue(self.scan(13, full=False))
        self.assertEqual((self.search.call_count, self.status()["last_error"]), (2, "down"))
        self.search.side_effect = None
        self.assertTrue(self.scan(13))
        self.assertEqual((self.search.call_count, self.status()["last_error"]), (3, None))

    def test_no_search_on_a_quick_scan(self):
        self.scan(full=False)
        self.search.assert_not_called()

    def test_other_sources_all_failing_is_still_a_failure(self):
        self.scan()
        other = MagicMock(KEY="other", COUNTRIES=["GB"], EVERY=0)
        other.search.side_effect = FetchError("down")
        with patch.dict(sources.SOURCES, {"other": other}):
            self.assertFalse(self.scan(1))
        self.assertEqual(self.search.call_count, 1)


if __name__ == "__main__":
    unittest.main()
