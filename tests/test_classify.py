import unittest

from classify import classify_elise as c
from sources.base import parse_listed_date


class T(unittest.TestCase):
    def test_series_limits(self):
        self.assertEqual(c("Lotus Elise", "120 ch", 2001, "120 ch (88 kW)")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "", 2003, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "Sport 135", 2001, "")["series"], "S1")
        self.assertIsNone(c("Lotus Elise", "120 PS", 1999, "")["series"])
        self.assertEqual(c("Lotus Elise 111S Series 1", "", None, "")["series"], "S1")
        self.assertEqual(c("Lotus Elise", "1.6", 2013, "136 PS")["group"], "s3-16")

    def test_conflicting_elise_evidence(self):
        for tag in ("S-2", "S 2", "Mk II", "Série II", "II", "S2 / S1", "S1 / S2", "Series Two",
                    "2nd generation", "tweede generatie", "2ª serie", "S1 MK2", "2"):
            with self.subTest(tag=tag):
                self.assertEqual(c("Lotus Elise " + tag, "", 1999, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise S 1.8", "", 2008, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise", "111 R", 1999, "")["group"], "s2-toy-r")
        self.assertEqual(c("Lotus Elise", "", 2005, "")["series"], "S2")
        self.assertNotEqual(c("Lotus Elise S1", "111S", 2000, "160 hp")["series"], "S1")

    def test_111s_power(self):
        ad = dict(title="Lotus Elise", version="Lotus Elise 111 S", year=2000, power="118 kW (160 hp)")
        self.assertEqual(c(**ad)["group"], "s2-rover-111s")
        self.assertEqual(c("Elise 111S", "", None, "116 kW")["series"], "S2")
        self.assertEqual(c("Elise Mk1 111S", "", 1999, "143 bhp")["group"], "s1-111s")
        self.assertEqual(c("Elise S1 Sport 160", "", 2000, "160 hp")["group"], "s1-sport")

    def test_require_positive_s1_evidence(self):
        from classify import classify
        for version in ("", "1.8", "S 1.8", "S 1,8", "111S", "Anniversary", "Sport 135"):
            result = classify("Lotus", "Elise", dict(title="Elise", version=version, year=1999,
                              image="S1.jpg", photo_checked=True, series="S1"))
            self.assertTrue(all(v is None for v in result.values()), version)
        for tag in ("MK1", "Mk I", "Series One", "Série 1", "S1", "1st generation"):
            self.assertEqual(c("Elise " + tag, "", 1999, "")["series"], "S1")
        self.assertIsNone(classify("Lotus", "Elise", dict(source="pistonheads", title="Lotus Elise S1",
                                                        version="1.8 convertible", year=1999))["series"])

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
