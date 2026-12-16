"""Offline parser test. Titles, prices, places and URLs are adverts seen on the live SELOC Cars pages;
the surrounding markup is a ClassiPress-style guess (the custom theme's HTML could not be inspected),
which is why the parser is tested against two different card layouts."""
import unittest

from sources import seloc as src

ARTICLES = """
<nav><a href="https://classifieds.seloc.org/ads/?seloc_category=cars">Cars</a></nav>
<article id="post-200746" class="post-200746 ad_listing">
  <a href="https://classifieds.seloc.org/ads/mr/"><img src="https://classifieds.seloc.tv/wp-content/uploads/2026/11/521740-300x225.jpeg"></a>
  <h3 class="entry-title"><a href="https://classifieds.seloc.org/ads/mr/">Lotus Elise 1998 50,000 miles</a></h3>
  <div class="price-wrap"><span class="post-price">&pound;12,500.00</span></div>
  <span class="ad-location">Pulborough, United Kingdom</span>
</article>
<article id="post-200811" class="ad_listing">
  <h3><a href="https://classifieds.seloc.org/ads/ardent-red-lotus-elise-111r-sc-touring/">Ardent Red Lotus Elise 111R SC Touring</a></h3>
  <p class="post-price">&pound;22,000.00</p><span class="ad-location">Hull</span>
</article>
<article id="post-195988"><h3><a href="/ads/lhd-elise-s2-111s-160-bhp-vvc-2003/">LHD Elise S2 111S , 160 bhp VVC, 2003</a></h3>
  <p>18.500 EUR</p></article>
<article id="post-203001"><h3><a href="/ads/2003-e39-touring-manual-530i-se/">2003 e39 touring manual 530i se</a></h3>
  <p>&pound;6,995.00</p></article>
<article id="post-209666"><h3><a href="/ads/lotus-s2-exige-240-cup/">Lotus S2 Exige 240 CUP track spec but road car</a></h3>
  <p>&pound;44,995.00</p></article>
<article id="post-208000"><h3><a href="/ads/elise-s1-34k-miles/">Elise S1 34k miles</a></h3><p>Offers</p></article>
"""
PLAIN = """
<div class="card"><a href="/ads/2012-evora-na-ips-in-excellent-condition/"><img data-src="https://classifieds.seloc.tv/wp-content/uploads/2026/10/evora.jpg" src="data:image/gif;base64,R0"></a>
<div><a href="/ads/2012-evora-na-ips-in-excellent-condition/">2012 Evora NA IPS in excellent condition</a></div><div>&pound;25,995.00</div><div>Marlborough</div></div>
<div class="card"><a href="/ads/lotus-elise-s2-111r-sports-racer-blue/">Lotus Elise S2 111R Sports Racer (Blue) For sale</a><div>YTM</div></div>
"""
CAR = {"make": "Lotus", "model": "Elise", "filters": {}}


class T(unittest.TestCase):
    def test_parse_articles(self):
        items = src.parse_page(ARTICLES)
        self.assertEqual(len(items), 6)
        a = items[0]
        self.assertEqual(a["id"], "seloc:200746")
        self.assertEqual(a["url"], "https://classifieds.seloc.org/ads/mr/")
        self.assertEqual((a["price"], a["currency"]), (12500, "GBP"))
        self.assertEqual(a["year"], 1998)
        self.assertEqual(a["mileage"], 80467)  # 50,000 miles
        self.assertEqual(a["city"], "Pulborough")
        self.assertEqual(a["image"], "https://classifieds.seloc.tv/wp-content/uploads/2026/11/521740.jpeg")
        self.assertEqual((items[2]["price"], items[2]["currency"]), (18500, "EUR"))
        self.assertEqual(items[2]["url"], "https://classifieds.seloc.org/ads/lhd-elise-s2-111s-160-bhp-vvc-2003/")
        self.assertIsNone(items[5]["price"])
        self.assertEqual(items[5]["mileage"], 54718)  # 34k miles

    def test_parse_plain(self):
        items = src.parse_page(PLAIN)
        self.assertEqual([i["id"] for i in items], ["seloc:2012-evora-na-ips-in-excellent-condition",
                                                    "seloc:lotus-elise-s2-111r-sports-racer-blue"])
        self.assertEqual(items[0]["price"], 25995)
        self.assertEqual(items[0]["title"], "2012 Evora NA IPS in excellent condition")
        self.assertTrue(items[0]["image"].endswith("/evora.jpg"))
        self.assertIsNone(items[1]["price"])

    def test_search_matches_make_model(self):
        orig_get, orig_sleep = src.http_get, src.polite_sleep
        src.http_get = lambda url, **kw: ARTICLES
        src.polite_sleep = lambda *a: None
        try:
            res = src.search(CAR, ["GB"], max_pages=3)
        finally:
            src.http_get, src.polite_sleep = orig_get, orig_sleep
        titles = [l["title"] for l in res.listings]
        self.assertEqual(len(titles), 4)  # 3 Elises incl. two without "Lotus" in the title, plus Ardent Red; no BMW/Exige
        self.assertIn("Lotus LHD Elise S2 111S , 160 bhp VVC, 2003", titles)
        self.assertTrue(res.complete)  # page 2 repeats page 1 -> stop

    def test_url(self):
        self.assertEqual(src.build_search_url(1), "https://classifieds.seloc.org/ads/?seloc_category=cars")
        self.assertEqual(src.build_search_url(3), "https://classifieds.seloc.org/ads/page/3/?seloc_category=cars")



class RealCardTests(unittest.TestCase):
    def test_cards(self):
        from tests._fixtures_dumps import SELOC_CARDS
        items = src.parse_page(SELOC_CARDS)
        self.assertEqual(len(items), 2)
        a, b = items
        self.assertEqual((a["price"], a["year"], a["city"]), (16995, 2002, "Sandbach"))
        self.assertEqual(a["mileage"], 127943)  # "79,500 Miles" in the excerpt
        self.assertEqual((b["price"], b["city"]), (17500, "Warsash"))  # "£17 500" had parsed as 17

if __name__ == "__main__":
    unittest.main()
