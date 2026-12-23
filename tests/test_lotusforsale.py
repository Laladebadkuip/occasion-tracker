import unittest
import urllib.error
from unittest.mock import patch
from sources.lotusforsale import LIST_URL, USER_AGENT, parse, search
from sources.base import BlockedError, LayoutError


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

    @patch("sources._site.urllib.request.urlopen")
    def test_identifies_itself_and_stops_when_refused(self, urlopen):
        urlopen.side_effect = urllib.error.HTTPError(LIST_URL, 401, "Unauthorized", {}, None)
        with self.assertRaises(BlockedError):
            search({"make": "Lotus", "model": "Elise"}, ["GB"], 1)
        self.assertEqual(urlopen.call_count, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual((request.full_url, request.get_header("User-agent")), (LIST_URL, USER_AGENT))


if __name__ == "__main__":
    unittest.main()
