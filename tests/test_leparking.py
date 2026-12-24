import json
import unittest
import urllib.parse
from datetime import datetime, timedelta
from unittest.mock import patch

import sources
from sources import _site, leparking
from sources.base import BlockedError, LayoutError

EXIGE = {"make": "Lotus", "model": "Exige"}
FILTER = "".join(f"<input onclick=\"set_criteria(&#039;id_pays&#039;,{i},&#039;{n}&#039;, this)\">"
                 for i, n in ((18, "FRANCE"), (2, "ROYAUME-UNI"), (25, "JAPON")))


def day(days_ago=10):
    return (datetime.now() - timedelta(days=days_ago)).strftime("%d/%m/%Y")


def ad(ident="100", country="fr", days=10, price="54900", year="2008", km="75000", color="GRIS",
       words="exige cup 240 carnet complet", desc=False, ld=True):
    return dict(locals())


def card(a):
    path = f"/voiture-occasion-detail/lotus-exige-cup-240/exige/C{a['ident']}.html"
    script = json.dumps({
        "@type": "Vehicle", "description": f"{a['words']}     Année {a['year']}\nKilomètre(s) {a['km']}",
        "color": a["color"], "productionDate": a["year"], "vehicleTransmission": " MANUELLE", "fuelType": " ESSENCE ",
        "mileageFromOdometer": {"value": a["km"]},
        "offers": {"price": a["price"], "priceCurrency": "EUR", "url": leparking.BASE + path,
                   "availableAtOrFrom": {"address": {"addressRegion": "HAUTS-DE-FRANCE"}}}}, ensure_ascii=False)
    script = script.replace("     ", "  \n  ")  # raw newlines inside a string, as on the site
    desc = f'<div class="desc">{a["words"]}</div>' if a["desc"] else ""
    return f"""<li class="li-result"><div class="figure">
<a class="external" name="leboncoin.fr" href="/tools/X/0/P/P.html"><picture>
<img src="https://img.leparking.fr/300x225/{a['ident']}.jpg"></picture></a>
<ul><li class="masquer-signaler"><a data-id="{a['ident']}" data-url="{path}" href="#"></a></li></ul></div>
<div class="block-title-list"><h2><a><span class="title-block brand">Lotus</span><span class="title-block">Exige</span>
<span class="title-block"><span class="nowrap">Cup 240</span><span class="nowrap">1.8</span><span class="nowrap">4X2</span>
</span></a></h2></div>{desc}<p class="btn-publication"> {day(a['days'])}</p>
<div class="location"><span class="sprite {a['country']}"></span></div></li>""" + (
        f'<script type="application/ld+json">{script}</script>' if a["ld"] else "")


TEASER = '<li class="premium-bloc li-result"><h2>Lotus Exige</h2><a href="/tools/T/0/P/PL.html">Auction</a></li>'


def page(*ads, number=1, total=None, critere=(), filters=""):
    context = {"tab_id": "t0", "cur_page": number, "critere": critere or [],
               "nb_results": str(len(ads) if total is None else total)}
    return (f"<html><script>var context={json.dumps(context)};</script>{filters}<ul>{TEASER}"
            + "".join(map(card, ads)) + "</ul></html>")


class LeparkingTests(unittest.TestCase):
    def search(self, *pages, countries=("FR", "GB"), max_pages=20):
        self.calls, replies = [], list(pages)

        def fetch(url, name, **kwargs):
            self.calls.append((url, kwargs))
            return replies.pop(0)

        with patch("sources.leparking.fetch", fetch), patch("sources.leparking.polite_sleep"):
            return leparking.search(EXIGE, list(countries), max_pages)

    def test_maps_the_fields(self):
        result = self.search(page(ad()))
        row = result.listings[0]
        wanted = {"id": "leparking:100", "title": "Lotus Exige Cup 240", "version": "exige cup 240 carnet complet",
                  "price": 54900, "currency": "EUR", "mileage": 75000, "year": 2008, "fuel": "Essence",
                  "gear": "Manuelle", "color": "Gray", "country": "FR", "city": "Hauts-De-France",
                  "seller": "via leboncoin.fr", "image": "https://img.leparking.fr/300x225/100.jpg",
                  "url": leparking.BASE + "/voiture-occasion-detail/lotus-exige-cup-240/exige/C100.html"}
        self.assertEqual({k: row[k] for k in wanted}, wanted)
        self.assertIsNotNone(row["listed_at"])
        self.assertEqual((result.total, result.complete, len(result.listings)), (1, True, 1))  # no teaser
        url, kwargs = self.calls[0]
        self.assertEqual(url, "https://www.leparking.fr/voiture-occasion/lotus-exige.html")
        self.assertEqual(kwargs, {"headers": {"User-Agent": "OccasionTracker/1.0 (personal used-car search)"},
                                  "form": None})

    def test_unknown_values_stay_empty_and_converted_price_country(self):
        result = self.search(page(ad(country="gb", color="INCONNU", year="NC", words="exige", desc=True)))
        row = result.listings[0]
        self.assertEqual((row["country"], row["currency"], row["year"], row["version"]), ("GB", "EUR", None, ""))
        self.assertFalse(row.get("color"))

    def test_leaves_out_other_countries_old_and_unpriced_ads(self):
        result = self.search(page(ad("1"), ad("2", country="jp"), ad("3", days=400), ad("4", price="")))
        self.assertEqual([r["id"] for r in result.listings], ["leparking:1"])
        self.assertTrue(result.complete)

    def test_keeps_a_repeated_car_once_and_stably(self):
        for order in (("9", "10"), ("10", "9")):
            result = self.search(page(*(ad(i) for i in order), ad("50", days=30)))
            self.assertEqual([r["id"] for r in result.listings], ["leparking:9"])
        self.assertEqual(self.search(page(ad("9", days=30), ad("10"))).listings[0]["id"], "leparking:10")
        self.assertEqual(len(self.search(page(ad("1", km="50"), ad("2", km="50"))).listings), 2)

    def test_pages_with_the_country_filter(self):
        ids = {"id_pays": ["18", "2"]}
        result = self.search(page(ad("1"), total=9, filters=FILTER),
                             page(ad("2", km="1000"), total=2, critere=ids),
                             page(ad("3", km="2000"), number=2, total=2, critere=ids))
        self.assertEqual([r["id"] for r in result.listings], ["leparking:2", "leparking:3"])
        self.assertEqual((result.total, result.complete), (2, True))
        for number, (url, kwargs) in enumerate(self.calls[1:], 1):
            form = kwargs["form"]
            self.assertEqual((form["reload"], form["tab"]), ("1", '["t0"]'))
            state = json.loads(form["ajax"])
            self.assertEqual((state["cur_page"], state["critere"]), (number, ids))
            self.assertEqual(url, self.calls[0][0])

    def test_goes_on_unfiltered_when_every_country_is_wanted(self):
        only_france = FILTER.split("<input")[1]
        result = self.search(page(ad("1"), total=2, filters="<input" + only_france),
                             page(ad("2", km="1000"), number=2, total=2))
        self.assertEqual((len(self.calls), len(result.listings), result.complete), (2, 2, True))

    def test_is_incomplete_on_a_wrong_repeated_or_unreadable_page(self):
        first = page(ad("1"), total=3)
        for second in (page(ad("2"), ad("3"), total=3), page(ad("1"), number=2, total=3),
                       page(ad("2", km="1"), ad("3", ld=False), number=2, total=3)):
            result = self.search(first, second, page(number=3, total=3))
            self.assertFalse(result.complete)
        self.assertEqual(len(self.search(first, page(ad("2", km="9000"), total=3)).listings), 1)

    def test_stops_at_the_page_limit(self):
        result = self.search(page(ad("1"), total=9), page(ad("2"), number=2, total=9), max_pages=1)
        self.assertEqual((len(self.calls), result.complete), (2, False))

    def test_blocked(self):
        def refuse(*args, **kwargs):
            raise BlockedError("Blocked by Leparking (bot check)")

        with patch("sources.leparking.fetch", refuse), self.assertRaises(BlockedError):
            leparking.search(EXIGE, ["FR"], 1)

    def test_layout_change(self):
        for body in ("<html></html>", page(total=5), page(ad(ld=False))):
            with self.assertRaises(LayoutError):
                self.search(body)

    def test_empty_result(self):
        result = self.search(page())
        self.assertEqual((result.listings, result.total, result.complete), ([], 0, True))

    def test_covers_every_country(self):
        self.assertEqual(sorted(leparking.COUNTRIES), sorted(sources.COUNTRY_NAMES))
        self.assertEqual(sorted(leparking.FRENCH.values()), sorted(sources.COUNTRY_NAMES))

    def test_fetch_posts_a_form(self):
        with patch("sources._site.urllib.request.urlopen", side_effect=OSError) as opened:
            with self.assertRaises(_site.FetchError):
                _site.fetch("https://example.org", "Example", form={"a": "1 2"})
        request = opened.call_args[0][0]
        self.assertEqual((request.get_method(), urllib.parse.parse_qs(request.data.decode())), ("POST", {"a": ["1 2"]}))
        self.assertEqual(request.get_header("Content-type"), "application/x-www-form-urlencoded")


if __name__ == "__main__":
    unittest.main()
