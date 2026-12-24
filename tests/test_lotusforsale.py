import unittest
import urllib.error
from unittest.mock import patch
from sources.lotusforsale import LIST_URL, USER_AGENT, parse, search
from sources.base import BlockedError, FetchError, LayoutError

ELISE = {"make": "Lotus", "model": "Elise"}
CARDS = """<article class="listing-item"><span class="post-price">£25,750.00</span>
  <h2><a href="https://www.lotusforsale.com/ads/2007-lotus-elise-111r-touring-2/">2007 Lotus Elise 111R Touring</a></h2></article>"""
ADVERT = """<article class="content-main post-1 ad_listing" id="post-1"><h1 class="entry-title">2007 Lotus Elise 111R Touring</h1>{sold}
  <section class="widget widget_cp_widget_listing_custom_fields"><table class="listing-custom-fields"><tbody>
  <tr id="cp_mileage"><td class="listing-custom-field-title">Mileage</td><td class="listing-custom-field-value">{mileage}</td></tr>
  <tr id="cp_city"><td class="listing-custom-field-title">Town/City</td><td class="listing-custom-field-value">Bedford</td></tr>
  </tbody></table></section>
  <section class="widget widget_cp_widget_listing_content"><p>Finished in Metallic Starlight Black with a black leather interior.</p>
  <p>This is the 189 BHP version with the 6 speed gearbox.</p></section>
  <div><a href="#">allonwhite</a> <span> Listing Owner </span></div></article>"""


class LotusForSaleTests(unittest.TestCase):
    def test_extracts_only_priced_ad_links(self):
        html = '''<h2>All Ads in Elise (8)</h2>
        <a href="/ads/2005-lotus-elise/">2005 Lotus Elise S2 £18,500</a>
        <a href="/ads/price-on-request/">Lotus Elise</a>'''
        got = parse(html)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["price"], 18500)
        self.assertEqual(got[0]["currency"], "GBP")
        self.assertEqual(got[0]["country"], "GB")
        self.assertEqual(got[0]["url"], "https://www.lotusforsale.com/ads/2005-lotus-elise/")

    def test_reads_the_photo_from_the_card_background(self):
        photo = "https://i0.wp.com/www.lotusforsale.com/wp-content/uploads/2026/07/906287.jpg?fit=745%2C559&ssl=1"
        link = "https://www.lotusforsale.com/ads/1998-lotus-elise-s1/"
        rows = parse(f'''<article id="post-80147" class="listing-item" role="article">
          <a class="entry-thumbnail" href="{link}"><div style="background-image: url({photo});" class="item-cover has-image">
          <span class="screen-reader-text">1998 Lotus Elise S1</span></div></a>
          <div class="content-inner"><span class="post-price">£20,950.00</span>
          <h2 class="h4 entry-title"><a href="{link}" rel="bookmark">1998 Lotus Elise S1</a></h2>
          <img src="https://secure.gravatar.com/avatar/1"></div></article>''')
        self.assertEqual([(r["title"], r["price"], r["image"]) for r in rows], [("1998 Lotus Elise S1", 20950, photo)])

    def test_separate_price_and_empty(self):
        rows = parse('<div class="post-block"><span>£ 19,900</span><a href="/ads/elise/">Elise S2</a></div>')
        self.assertEqual(rows[0]["price"], 19900)
        self.assertEqual(parse("All Ads in Elise (0)"), [])

    def test_unknown_or_unpriced_layout_fails(self):
        with self.assertRaises(LayoutError):
            parse('<h1>All Ads in Elise (8)</h1><p>changed page</p>')

    def run_search(self, *answers):
        with patch("sources.lotusforsale.fetch", side_effect=[CARDS, *answers]) as fetch, \
                patch("sources.lotusforsale.polite_sleep"):
            self.result = search(ELISE, ["GB"], 1)
            return self.result.listings, fetch

    def test_advert_page_completes_the_card(self):
        rows, fetch = self.run_search(ADVERT.format(sold="", mileage="42416"))
        row = rows[0]
        self.assertEqual((row["mileage"], row["city"], row["seller"], row["color"], row["detail_bhp"], row["year"], row["price"]),
                         (68262, "Bedford", "allonwhite", "Black", 189, 2007, 25750))
        self.assertEqual(fetch.call_args.args[0], row["url"])
        self.assertEqual(self.run_search(ADVERT.format(sold="", mileage="42,000 km"))[0][0]["mileage"], 42000)
        self.assertIsNone(self.run_search(ADVERT.format(sold="", mileage=""))[0][0]["mileage"])

    def test_sold_car_is_dropped(self):
        self.assertEqual(self.run_search(ADVERT.format(sold="<p>This item has been sold.</p>", mileage="12100"))[0], [])
        self.assertTrue(self.result.complete)  # so the tracker stops showing it now
        with patch(__name__ + ".CARDS", CARDS + '<a class="page-numbers" href="/page/2/">2</a>'):
            self.run_search(ADVERT.format(sold="", mileage=""))
        self.assertFalse(self.result.complete)

    def test_unreadable_advert_keeps_the_card_but_a_refusal_stops(self):
        self.assertEqual([(r["price"], r["mileage"]) for r in self.run_search(FetchError("LotusForSale returned HTTP 500"))[0]],
                         [(25750, None)])
        with self.assertRaises(BlockedError):
            self.run_search(BlockedError("Blocked"))

    @patch("sources._site.urllib.request.urlopen")
    def test_identifies_itself_and_stops_when_refused(self, urlopen):
        urlopen.side_effect = urllib.error.HTTPError(LIST_URL, 401, "Unauthorized", {}, None)
        with self.assertRaises(BlockedError):
            search({"make": "Lotus", "model": "Elise"}, ["GB"], 1)
        self.assertEqual(urlopen.call_count, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual((request.full_url, request.get_header("User-agent")), (LIST_URL, USER_AGENT))


    def test_exige_reads_both_generation_categories(self):
        def card(name):
            return f'<article><span>£46,500</span><a href="/ads/{name}/">2009 Lotus Exige {name}</a></article>'
        exige = {"make": "Lotus", "model": "Exige"}
        with patch("sources.lotusforsale.fetch", side_effect=[card("s2"), card("v6")]) as fetch, \
                patch("sources.lotusforsale.polite_sleep"), patch("sources.lotusforsale.MAX_DETAILS", 0):
            result = search(exige, ["GB"], 1)
        self.assertEqual([c.args[0].rsplit("/", 2)[1] for c in fetch.call_args_list], ["exige-s1-s2", "exige-v6"])
        self.assertEqual(len(result.listings), 2)
        with patch("sources.lotusforsale.fetch",
                   side_effect=["All Ads in Exige S1/S2 (0)", "All Ads in Exige V6 (0)"]), \
                patch("sources.lotusforsale.polite_sleep"):
            self.assertEqual(search(exige, ["GB"], 1).listings, [])

if __name__ == "__main__":
    unittest.main()
