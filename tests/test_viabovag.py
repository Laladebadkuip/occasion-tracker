import unittest
from unittest.mock import patch

from sources import viabovag
from sources.base import LayoutError

DETAIL = "/auto/aanbod/lotus-elise-18-16v-111-r-airco-dealer-onderhouden-4-punts-gordel-bv8ym1u"
CARD = f"""
<a href="{DETAIL}"><img alt="Lotus Elise" src="https://stsharedprdweu.blob.core.windows.net/vehicles-media/4359/media.0061-1920w.jpg"><h2>Lotus Elise</h2>
<p>1.8-16V 111 R - Airco</p><span>31.707 km</span><span>11-2004</span>
<span>Benzine</span><span>Handgeschakeld</span><span>192 pk (141 kW)</span>
<strong>42.900,-</strong></a>
"""


class ViaBovagTest(unittest.TestCase):
    def test_search_reads_offer(self):
        with patch.object(viabovag, "http_get", return_value="<button>Toon 1 auto</button>" + CARD) as get:
            result = viabovag.search({"make": "Lotus", "model": "Elise"}, ["NL"], 1)
        get.assert_called_once_with("https://www.viabovag.nl/auto/merk-lotus/model-elise/occasion", source=viabovag.NAME)
        self.assertTrue(result.complete)
        self.assertEqual(result.listings[0]["id"], "viabovag:bv8ym1u")
        self.assertEqual(result.listings[0]["url"], viabovag.ORIGIN + DETAIL)
        self.assertEqual(result.listings[0]["price"], 42900)
        self.assertEqual(result.listings[0]["mileage"], 31707)
        self.assertEqual(result.listings[0]["year"], 2004)
        self.assertEqual(result.listings[0]["image"],
                         "https://stsharedprdweu.blob.core.windows.net/vehicles-media/4359/media.0061-640w.jpg")

    def test_partial_and_duplicate_results(self):
        result = viabovag.parse_page("<button>Toon 1.323 auto's</button>" + CARD * 2)
        self.assertEqual(result.total, 1323)
        self.assertFalse(result.complete)
        self.assertEqual(len(result.listings), 1)

    def test_explicit_empty_and_unknown_layout(self):
        self.assertTrue(viabovag.parse_page("<button>Toon 0 auto's</button>").complete)
        with self.assertRaises(LayoutError):
            viabovag.parse_page("<html>Something changed</html>")
