import unittest
import unittest.mock

from classify import classify_elise as c
from sources.base import parse_listed_date


class T(unittest.TestCase):
    def test_series_limits(self):
        self.assertEqual(c("Lotus Elise", "120 ch", 2001, "120 ch (88 kW)")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "", 2003, "")["series"], "S2")
        self.assertEqual(c("Lotus Elise S1", "Sport 135", 2001, "")["series"], "S1")
        r = c("Lotus Elise", "120 PS", 1999, "")
        self.assertEqual((r["series"], r["series_estimated"]), ("S1", True))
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

    def test_sprint_is_also_a_race(self):
        self.assertEqual(c("Lotus Elise Series One 1.8 Yellow Sprint Track Day", "", None, "")["series"], "S1")
        self.assertEqual(c("Lotus Elise Sprint 220", "", None, "")["series"], "S3")

    def test_111s_power(self):
        ad = dict(title="Lotus Elise", version="Lotus Elise 111 S", year=2000, power="118 kW (160 hp)")
        self.assertEqual(c(**ad)["group"], "s2-rover-111s")
        self.assertEqual(c("Elise 111S", "", None, "116 kW")["series"], "S2")
        self.assertEqual(c("Elise Mk1 111S", "", 1999, "143 bhp")["group"], "s1-111s")
        self.assertEqual(c("Elise S1 Sport 160", "", 2000, "160 hp")["group"], "s1-sport")

    def test_year_alone_only_estimates_s1(self):
        from classify import classify
        ad = lambda version, year, **more: classify("Lotus", "Elise", dict(title="Elise", version=version, year=year,
                                                    image="S1.jpg", photo_checked=True, series="S1", **more))
        for version in ("", "1.8", "S 1.8", "S 1,8", "111S", "Anniversary", "Sport 135"):
            for year in (1996, 1999):
                result = ad(version, year)
                self.assertEqual((result["series"], result["series_estimated"], result["engine"]),
                                 ("S1", True, "rover"), version)
            for year in (2000, None, 1988, 1995):
                result = ad(version, year)
                self.assertFalse(result.pop("series_estimated"))
                self.assertTrue(all(v is None for v in result.values()), (version, year))
        self.assertEqual(ad("111S", 1998)["group"], "s1-111s")
        self.assertEqual(ad("Sport 135", 1998)["group"], "s1-sport")
        for tag in ("MK1", "Mk I", "Series One", "Série 1", "S1", "1st generation"):
            result = c("Elise " + tag, "", 1999, "")
            self.assertEqual((result["series"], result["series_estimated"]), ("S1", False), tag)
        # PistonHeads category titles are no evidence either.
        for year, series in ((1999, "S1"), (2000, None)):
            result = classify("Lotus", "Elise", dict(source="pistonheads", title="Lotus Elise S1",
                                                     version="1.8 convertible", year=year))
            self.assertEqual((result["series"], result["series_estimated"]), (series, bool(series)))

    def test_series_estimated(self):
        for title, year, series, estimated in (
                ("Lotus Elise", 2001, "S2", True), ("Lotus Elise", 2010, "S2", True), ("Lotus Elise", 2011, "S3", True),
                ("Lotus Elise S2", 2005, "S2", False), ("Lotus Elise S3", None, "S3", False),
                ("Lotus Elise 111R", 2005, "S2", False), ("Lotus Elise S2", 1999, "S2", False),
                ("Lotus Elise 111S S1", 1999, "S1", True)):
            with self.subTest(title=title, year=year):
                result = c(title, "160 hp" if "111S" in title else "", year, "")
                self.assertEqual((result["series"], result["series_estimated"]), (series, estimated))

    def test_preset_generations_are_estimates(self):
        import classify
        preset = {"generations": [{"key": "A", "label": "A", "years": [2000, 2005]}]}
        with unittest.mock.patch.dict(classify.PRESETS, {"Make|Model": preset}):
            for year, series in ((2003, "A"), (2010, None), (None, None)):
                result = classify.classify("Make", "Model", dict(year=year))
                self.assertEqual((result["series"], result["series_estimated"]), (series, bool(series)))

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
