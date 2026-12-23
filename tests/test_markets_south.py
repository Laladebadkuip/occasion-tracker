"""Offline tests for the Italian, Spanish, French and eBay UK sources. Fixtures are trimmed copies of real markup."""
import json
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from sources import automobileit, cochesnet, ebayuk, largus, wallapop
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


# ---- eBay UK ---------------------------------------------------------------------------------------------------------
def eb_item(number, title, **extra):
    row = {"itemId": f"v1|{number}|0", "title": title, "price": {"value": "18995.0", "currency": "GBP"},
           "buyingOptions": ["FIXED_PRICE"], "itemWebUrl": f"https://www.ebay.co.uk/itm/{number}?hash=item1&amdata=x",
           "image": {"imageUrl": "https://i.ebayimg.com/images/g/abc/s-l1600.jpg"}, "itemCreationDate": "2026-12-10T09:30:00.000Z",
           "itemLocation": {"postalCode": "AB1***", "country": "GB"}, "seller": {"username": "someone42"}}
    row.update(extra)
    return row


class EbayUkTest(unittest.TestCase):
    def setUp(self):
        ebayuk._cache.update(token=None, until=0)
        patcher = patch.dict("os.environ", {"EBAY_CLIENT_ID": "id", "EBAY_CLIENT_SECRET": "secret"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def search(self, items, total=None):
        reply = json.dumps({"total": len(items) if total is None else total, "itemSummaries": items})
        with patch.object(ebayuk, "token", return_value="tok"), patch.object(ebayuk, "fetch", return_value=reply) as request:
            return ebayuk.search(ELISE, ["GB"], 3), request

    def test_fixed_price_auction_and_dropped_ones(self):
        auction = eb_item(2, "Lotus Elise S2 111S 2003", buyingOptions=["AUCTION"], currentBidPrice={"value": "7100.0", "currency": "GBP"},
                          itemEndDate="2026-12-21T19:00:00.000Z")
        found, request = self.search([eb_item(1, "Lotus Elise S1 1999 46,000 miles"), auction, eb_item(3, "Lotus Elise front bumper"),
                                      eb_item(4, "Lotus Elise 1:18 diecast model"), eb_item(5, "Lotus Exige S 2007")])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"ebayuk:1", "ebayuk:2"})
        fixed, bid = rows["ebayuk:1"], rows["ebayuk:2"]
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

    def test_classified_adverts_are_asked_for_and_kept(self):
        found, request = self.search([eb_item(6, "Lotus Elise S2 2005", buyingOptions=["CLASSIFIED_AD"])])
        self.assertIn("CLASSIFIED_AD", request.call_args[0][0])
        self.assertEqual([(r["id"], r["price"]) for r in found.listings], [("ebayuk:6", 18995)])
        self.assertFalse(found.listings[0].get("auction"))

    def test_unrecognised_reply(self):
        with patch.object(ebayuk, "token", return_value="tok"), patch.object(ebayuk, "fetch", return_value='{"errors": []}'):
            with self.assertRaises(LayoutError):
                ebayuk.search(ELISE, ["GB"], 1)
        self.assertEqual(self.search([], 0)[0].listings, [])

    def test_no_key_means_no_request(self):
        with patch.dict("os.environ", {"EBAY_CLIENT_ID": "", "EBAY_CLIENT_SECRET": ""}):
            with patch("urllib.request.urlopen") as opened, patch.object(ebayuk, "fetch") as request:
                with self.assertRaisesRegex(FetchError, "free API key"):
                    ebayuk.search(ELISE, ["GB"], 1)
                opened.assert_not_called()
                request.assert_not_called()

    def test_other_countries_make_no_request(self):
        with patch("urllib.request.urlopen") as opened:
            never_asked(self, ebayuk)
            opened.assert_not_called()

    def test_token_request_and_refusal(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"access_token": "abc", "expires_in": 7200}'
        with patch("urllib.request.urlopen", return_value=response) as opened:
            self.assertEqual(ebayuk.token(), "abc")
            self.assertEqual(ebayuk.token(), "abc")  # cached
        opened.assert_called_once()
        sent = opened.call_args[0][0]
        self.assertEqual(sent.full_url, "https://api.ebay.com/identity/v1/oauth2/token")
        self.assertIn(b"grant_type=client_credentials", sent.data)
        ebayuk._cache.update(token=None, until=0)
        error = urllib.error.HTTPError(ebayuk.TOKEN_URL, 401, "no", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(BlockedError) as caught:
                ebayuk.token()
        self.assertNotIn("secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
