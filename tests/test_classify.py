import unittest

from classify import classify_elise as c
from sources.base import parse_listed_date


class T(unittest.TestCase):
    def test_series_limits(self):
        self.assertEqual(c("Lotus Elise", "120 ch", 2001, "120 ch (88 kW)")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "", 2003, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "Sport 135", 2001, "")["series"], "S1")
        self.assertEqual(c("Lotus Elise", "120 PS", 1999, "")["series"], "S1")
        self.assertEqual(c("Lotus Elise 111S Series 1", "", None, "")["series"], "S1")
        self.assertEqual(c("Lotus Elise", "1.6", 2013, "136 PS")["group"], "s3-16")

    def test_conflicting_elise_evidence(self):
        for tag in ("S-2", "S 2", "Mk II", "Série II", "II", "S2 / S1"):
            with self.subTest(tag=tag):
                self.assertEqual(c("Lotus Elise " + tag, "", 1999, "", photo="S1")["series"], "S2")
        self.assertEqual(c("Lotus Elise S 1.8", "", 2008, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise", "111 R", 1999, "", photo="S1")["group"], "s2-toy-r")
        self.assertEqual(c("Lotus Elise", "", 2005, "", photo="S1")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "111S", 2000, "160 hp")["series"], "S1")

    def test_111s_power(self):
        from classify import needs_photo_check
        ad = dict(title="Lotus Elise", version="Lotus Elise 111 S", year=2000, power="118 kW (160 hp)")
        self.assertEqual(c(**ad, photo="S1")["group"], "s2-rover-111s")
        self.assertFalse(needs_photo_check(dict(ad, image="x")))
        self.assertEqual(c("Elise 111S", "", None, "116 kW")["series"], "S2")
        self.assertEqual(c("Elise 111S", "", 1999, "143 bhp")["group"], "s1-111s")
        self.assertEqual(c("Elise Sport 160", "", 2000, "160 hp")["group"], "s1-sport")

    def test_s2_engines(self):
        self.assertEqual(c("Lotus Elise", "", 2002, "122 PS")["engine"], "rover")
        self.assertEqual(c("Lotus Elise 111R", "", 2005, "")["group"], "s2-toy-r")
        self.assertEqual(c("Lotus Elise", "", 2008, "136 PS")["group"], "s2-toy-s")
        self.assertEqual(c("Lotus Elise SC", "", 2009, "220 PS")["group"], "s2-toy-sc")

    def test_dates(self):
        self.assertIsNotNone(parse_listed_date("5 dec 26"))
        self.assertIsNotNone(parse_listed_date("02.12.2026"))
        self.assertIsNone(parse_listed_date("datum"))


if __name__ == "__main__":
    unittest.main()


class PhotoTest(unittest.TestCase):
    def test_photo_overrides_year_not_tag(self):
        self.assertEqual(c("Lotus Elise", "120 PS", 2000, "", photo="S2")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "", 2000, "", photo="S2")["series"], "S1")
        self.assertEqual(c("Lotus Elise", "120 PS", 2000, "", photo="UNSURE")["series"], "S1")

    def test_needs_check(self):
        from classify import needs_photo_check
        self.assertTrue(needs_photo_check({"title": "Lotus Elise", "version": "120 PS", "year": 1999, "image": "x"}))
        self.assertFalse(needs_photo_check({"title": "Lotus Elise S1", "year": 1999, "image": "x"}))
        self.assertFalse(needs_photo_check({"title": "Lotus Elise", "year": 1999, "image": None}))
