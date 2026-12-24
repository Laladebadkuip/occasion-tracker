"""Offline parser test. Fixtures follow the listing shape documented by public AutoTrack scrapers
(Dutch-keyed dicts: advertentie_id, prijs, autogegevens, aanbieder, media.photos)."""
import json
import unittest
from unittest import mock

from sources import autotrack as src

AD = {
    "advertentie_id": 59900855, "url": "https://www.autotrack.nl/a/lotus-elise-benzine-2019-59900855",
    "datum_geplaatst": "2026-12-01T10:00:00Z", "kenteken": "TX381J",
    "prijs": {"bedrag": 54950, "totaal": 54950, "inclusief_btw": True},
    "autogegevens": {"algemeen": {"merknaam": "Lotus", "modelnaam": "Elise", "uitvoering": "Sport 220",
                                  "brandstofsoort": "Benzine", "transmissietype": "Handgeschakeld"},
                     "geschiedenis": {"kilometerstand": 18000, "bouwjaar": 2019},
                     "motor": {"vermogen_pk": 220, "vermogen_kw": 162}},
    "aanbieder": {"soort_slug": "dealer", "aanbiedergegevens": {"naam": "Lotus Centre", "plaatsnaam": "Amersfoort"}},
    "media": {"photos": ["59900855/0-0123456789abcdef0123456789abcdef.jpg"]},
}
HTML = ('<html><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": {"results": {"totalResults": 1, "advertenties": [AD]}}}})
        + "</script></html>")


class T(unittest.TestCase):
    def test_parse(self):
        items, total = src.parse_page(HTML)
        self.assertEqual(total, 1)
        l = items[0]
        self.assertEqual(l["id"], "autotrack:59900855")
        self.assertEqual(l["url"], AD["url"])
        self.assertEqual((l["price"], l["year"], l["mileage"]), (54950, 2019, 18000))
        self.assertEqual((l["title"], l["version"], l["gear"]), ("Lotus Elise", "Sport 220", "Handgeschakeld"))
        self.assertEqual(l["image"], "https://cdn.autotrack.nl/59900855/0-0123456789abcdef0123456789abcdef.jpg?h=338&w=450")
        self.assertEqual((l["seller"], l["city"]), ("Lotus Centre", "Amersfoort"))

    def test_two_cars_share_the_make_pages(self):
        exige = dict(AD, advertentie_id=2, url="https://www.autotrack.nl/a/2", autogegevens=dict(
            AD["autogegevens"], algemeen=dict(AD["autogegevens"]["algemeen"], modelnaam="Exige")))
        page = HTML.replace(json.dumps([AD]), json.dumps([AD, exige])).replace('"totalResults": 1', '"totalResults": 2')
        with mock.patch.dict(src._pages, clear=True), mock.patch.object(src, "public_text", return_value=page) as get:
            found = [src.search({"make": "Lotus", "model": m}, ["NL"]).listings for m in ("Elise", "Exige")]
            get.assert_called_once()
        self.assertEqual([[r["id"] for r in rows] for rows in found], [["autotrack:59900855"], ["autotrack:2"]])
        # A page that could not be read is asked for again.
        with mock.patch.dict(src._pages, clear=True), mock.patch.object(src, "public_text", return_value="<html>") as get:
            for _ in range(2):
                self.assertRaises(src.LayoutError, src.search, {"make": "Lotus", "model": "Exige"}, ["NL"])
            self.assertEqual(get.call_count, 2)

    def test_url(self):
        url = src.build_search_url({"make": "Lotus", "model": "Elise", "filters": {}}, ["NL"], 3)
        self.assertEqual(src.build_search_url({"make": "Lotus", "model": "Elise"}), "https://www.autotrack.nl/aanbod/merk/lotus")
        self.assertIn("data.merkModel.filter.0.slug=lotus", url)
        for part in ("pageNumber=3", "pageSize=30"):
            self.assertIn(part, url)


if __name__ == "__main__":
    unittest.main()
