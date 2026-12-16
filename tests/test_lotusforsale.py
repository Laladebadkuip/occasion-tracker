import unittest
from sources.lotusforsale import parse
from sources.base import LayoutError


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

    def test_separate_price_and_empty(self):
        rows = parse('<div class="post-block"><span>£ 19,900</span><a href="/ads/elise/">Elise S2</a></div>')
        self.assertEqual(rows[0]["price"], 19900)
        self.assertEqual(parse("All Ads in Elise (0)"), [])

    def test_unknown_or_unpriced_layout_fails(self):
        with self.assertRaises(LayoutError):
            parse('<h1>All Ads in Elise (8)</h1><p>changed page</p>')


if __name__ == "__main__":
    unittest.main()
