"""Offline parser test. The card markup follows the 2026 Astro result layout (article[data-adid] >
[image column, content column: meta spans / h3 + snippet + price / tag spans]) as parsed by the
kleinanzeigen-mcp-v2 project; the listing values are ones seen on the live Lotus Elise search."""
import unittest

from sources import kleinanzeigen as src

CARD = """
<article class="relative" data-adid="3290259289"
  data-href="/s-anzeige/lotus-elise-1-8-s-supercharged-220-ps-alpine-6-gang-/3290259289-216-17640">
  <div data-image-container><img src="https://img.kleinanzeigen.de/api/v1/prod-ads/images/ab/abc123?rule=$_2.AUTO" alt="">
    <div>12</div></div>
  <div>
    <div><span>55270 Schwabenheim an der Selz</span><span>Heute, 10:28</span></div>
    <div>
      <h3><a href="/s-anzeige/lotus-elise-1-8-s-supercharged-220-ps-alpine-6-gang-/3290259289-216-17640">Lotus Elise 1.8 S Supercharged 220 PS |Alpine|6-Gang|</a></h3>
      <p>Verkaufe meine Lotus Elise S3 in sehr gutem Zustand &amp; scheckheftgepflegt</p>
      <div><p>43.999 &euro;</p><p>45.500 &euro;</p></div>
    </div>
    <div><span>49.074 km</span><span>EZ 04/2008</span></div>
  </div>
</article>
<article class="relative" data-adid="3533769289"
  data-href="/s-anzeige/lotus-elise-mk-1-lh-1-hd-unfallfrei/3533769289-216-3526">
  <div data-image-container><img src="https://img.kleinanzeigen.de/api/v1/prod-ads/images/cd/def456?rule=$_2.AUTO"></div>
  <div>
    <div><span>14167 Berlin-Zehlendorf</span><span>27.11.2026</span></div>
    <div>
      <h3><a href="/s-anzeige/lotus-elise-mk-1-lh-1-hd-unfallfrei/3533769289-216-3526">Lotus Elise MK 1 LH 1.Hd. Unfallfrei</a></h3>
      <p>Erste Hand, unfallfrei.</p>
      <div><p>34.500 &euro; VB</p></div>
    </div>
    <div><span>47.000 km</span><span>EZ 04/1998</span></div>
    <div><a href="/pro/sportwagen-muster"><span>Sportwagen Muster GmbH</span></a></div>
  </div>
</article>
<article class="relative" data-adid="111" data-href="/s-anzeige/lotus-elise-hardtop/111-216-1">
  <div><div><span>10115 Berlin</span></div><div><h3><a href="#">Hardtop f&uuml;r Opel Speedster</a></h3>
  <p>passt auch auf Elise</p><div><p>900 &euro;</p></div></div></div>
</article>
"""
HTML = ('<html><body><div>1 - 3 von 3 Ergebnissen</div><ul id="srchrslt-adtable">' + CARD + "</ul>"
        '<ul id="srchrslt-adtable-altads"><article data-adid="999" data-href="/s-anzeige/x/999">'
        "<h3>Lotus Elise woanders</h3></article></ul></body></html>")
CAR = {"make": "Lotus", "model": "Elise", "filters": {"price_to": 50000}}


class T(unittest.TestCase):
    def test_parse(self):
        items, total = src.parse_page(HTML)
        self.assertEqual(total, 3)
        self.assertEqual([i["id"] for i in items], ["kleinanzeigen:3290259289", "kleinanzeigen:3533769289",
                                                    "kleinanzeigen:111"])  # alt ads are skipped
        a, b = items[0], items[1]
        self.assertEqual(a["price"], 43999)
        self.assertEqual(a["mileage"], 49074)
        self.assertEqual(a["year"], 2008)
        self.assertEqual(a["city"], "Schwabenheim an der Selz")
        self.assertEqual(a["country"], "DE")
        self.assertTrue(a["url"].startswith("https://www.kleinanzeigen.de/s-anzeige/lotus-elise-1-8"))
        self.assertTrue(a["image"].endswith("?rule=$_59.AUTO"))
        self.assertEqual(b["price"], 34500)
        self.assertEqual(b["year"], 1998)
        self.assertEqual(b["seller"], "Sportwagen Muster GmbH")

    def test_search_filters_unrelated(self):
        orig_get, orig_sleep = src.http_get, src.polite_sleep
        src.http_get = lambda url, **kw: HTML
        src.polite_sleep = lambda *a: None
        try:
            res = src.search(CAR, ["DE"], max_pages=2)
        finally:
            src.http_get, src.polite_sleep = orig_get, orig_sleep
        self.assertEqual(len(res.listings), 2)  # the Opel hardtop ad does not mention Lotus
        self.assertTrue(res.complete)
        self.assertNotIn("_snippet", res.listings[0])

    def test_url(self):
        url = src.build_search_url(CAR, page=2)
        self.assertIn("/s-suchanfrage.html?", url)
        self.assertIn("keywords=Lotus+Elise", url)
        self.assertIn("categoryId=216", url)
        self.assertIn("maxPrice=50000", url)
        self.assertIn("sortingField=SORTING_DATE", url)
        self.assertIn("pageNum=2", url)


if __name__ == "__main__":
    unittest.main()
