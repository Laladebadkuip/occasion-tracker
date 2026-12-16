import unittest

from sources.autowereld import parse_feed, search
from sources.base import LayoutError


SAMPLE = """<?xml version='1.0'?><rss><channel><item><title>Lotus Elise S1 1.8</title>
<link>https://www.autowereld.nl/lotus/elise/s1-123/details.html</link>
<description>€ 27.950, 115.800 km, 1999, Benzine</description></item></channel></rss>"""


class AutoWereldTests(unittest.TestCase):
    def test_parse_feed(self):
        rows = parse_feed(SAMPLE)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], 27950)
        self.assertEqual(rows[0]["mileage"], 115800)
        self.assertEqual(rows[0]["year"], 1999)
        self.assertEqual(rows[0]["country"], "NL")

    def test_bad_feed_raises_layout_error(self):
        with self.assertRaises(LayoutError):
            parse_feed("<html/>")

    def test_empty_stock(self):
        self.assertEqual(parse_feed("<rss><channel/></rss>"), [])

    def test_unique_ids(self):
        self.assertEqual(parse_feed(SAMPLE)[0]["id"], "autowereld:s1-123")

    def test_non_nl_short_circuits(self):
        self.assertTrue(search({"make": "Lotus", "model": "Elise"}, ["BE"], 1).complete)


if __name__ == "__main__":
    unittest.main()
