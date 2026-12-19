import unittest

from sources.autowereld import parse_feed, photo_url, search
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

    def test_rss_vehicle_photo_uses_the_public_cdn(self):
        rss = SAMPLE.replace(
            "<description>€ 27.950, 115.800 km, 1999, Benzine</description>",
            '<description><![CDATA[<img src="https://www.autowereld.nl/I790653490/240x180/lotus-elise-1-8-16v-r-1-8-16v-r.jpg" />'
            '<br /><b>Vraagprijs</b>: € 35.395<br /><b>Bouwjaar</b>: 2006'
            '<br /><b>Kilometerstand</b>: 119.925 km]]></description>',
        )
        row = parse_feed(rss)[0]
        self.assertEqual(row["image"], "https://cdn.autowereld.nl/I790653490/240x180/lotus-elise-1-8-16v-r-1-8-16v-r.jpg")
        self.assertEqual(row["price"], 35395)
        self.assertEqual(row["mileage"], 119925)

    def test_preserves_other_image_urls(self):
        for image in (
            "https://www.autowereld.nl/car.jpg",
            "https://cdn.autowereld.nl/I790653490/240x180/car.jpg",
            "https://example.com/I790653490/240x180/car.jpg",
            None,
        ):
            with self.subTest(image=image):
                self.assertEqual(photo_url(image), image)

    def test_non_nl_short_circuits(self):
        self.assertTrue(search({"make": "Lotus", "model": "Elise"}, ["BE"], 1).complete)


if __name__ == "__main__":
    unittest.main()
