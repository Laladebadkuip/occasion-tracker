import unittest

from vehicle_specs import specs


class VehicleSpecsTest(unittest.TestCase):
    def test_stated_power(self):
        for text, bhp in (("141 kW (192 PS)", 189), ("120 PK", 118), ("88,0 kW", 118),
                          ("220 ch", 217), ("192 CV", 189), ("156 hp", 156), ("211bhp", 211)):
            with self.subTest(text=text):
                self.assertEqual(specs({"title": "Lotus Elise 111R", "power": text}),
                                 {"bhp": bhp, "bhp_estimated": False, "drive": ""})
        self.assertEqual(specs({"description": "9 CV fiscaux. 136 ch"})["bhp"], 134)
        self.assertEqual(specs({"version": "Honda 220 bhp", "title": "111R"})["bhp"], 220)
        self.assertIsNone(specs({"power": "120", "description": "10 CV"})["bhp"])

    def test_estimates(self):
        for version, year, bhp in (("S1", None, 118), ("111 S", 1999, 143),
                                   ("111S", 2003, 156), ("S2 111S", None, 156),
                                   ("111R", None, 189), ("S2 S", 2007, 134), ("SC", 2008, 217),
                                   ("1.6 Club Racer", None, 134), ("Sport 220", None, 217),
                                   ("Sport 240 Final Edition", 2021, 240),
                                   ("Cup 250 Final Edition", 2021, 245)):
            with self.subTest(version=version):
                self.assertEqual(specs({"make": "Lotus", "model": "Elise", "version": version, "year": year}),
                                 {"bhp": bhp, "bhp_estimated": True, "drive": ""})

    def test_variants_in_missing_ads(self):
        for title, year, bhp in (
            ("Elise S1 111 MMC", 1998, 118), ("Elise Roadster Typ 111", 1998, 118),
            ("Elise 1.8-16V 120 LHD", 1998, 118), ("Elise S1 Sport 135", 1998, 135),
            ("Elise S2 Sport 135", 2002, 133), ("Elise 1.8-16V R", 2006, 189),
            ("Elise Roadster 1.6i 136 Sport", 2019, 134), ("Elise S3 220", 2017, 217),
            ("Elise S2 Type 23", 2003, 120), ("Elise S2 Type 49", 2002, 120),
            ("Elise S2 JPS Type 72", 2002, 120), ("Elise S3 CR", 2012, 134),
            ("Elise S2 111", 2001, 120), ("Elise S2 111", 2002, None),
            ("Elise S1 Type 49", 2000, None), ("Elise S1 111S", 1997, None),
            ("Elise S3 220 km", 2017, None), ("EliseSport 135", None, None),
            ("Opel Speedster/Lotus Elise Chassis", 2001, None),
        ):
            with self.subTest(title=title, year=year):
                got = specs({"make": "Lotus", "model": "Elise", "title": title, "year": year})
                self.assertEqual(got["bhp"], bhp)
                self.assertEqual(got["bhp_estimated"], bhp is not None)

    def test_estimated_s1_does_not_narrow_power(self):
        for extra in (dict(year=1999), dict(year=1998, version="111S"), dict(year=1998, title="Elise Sport 135"),
                      dict(year=1997), dict(year=1999, version="1.8"), dict(year=1998, version="111R")):
            ad = {"make": "Lotus", "model": "Elise", "title": "Lotus Elise", **extra}
            with self.subTest(**extra):
                self.assertEqual(specs(dict(ad, series="S1", series_estimated=True)), specs(ad))
        ad = {"make": "Lotus", "model": "Elise", "title": "Lotus Elise", "year": 1999}
        self.assertIsNone(specs(dict(ad, series="S1", series_estimated=True))["bhp"])
        self.assertEqual(specs(dict(ad, series="S1", series_estimated=False))["bhp"], 118)
        # A year-only S2 or S3 still counts.
        ad = {"make": "Lotus", "model": "Elise", "title": "Elise 220", "year": 2017}
        self.assertEqual(specs(dict(ad, series="S3", series_estimated=True))["bhp"], 217)

    def test_no_estimate(self):
        for title in ("Lotus Elise", "Elise 111S", "Elise S1 Honda K20", "Elise S1 Sport 160",
                      "Elise S2", "Elise S3", "Elise S1 S2", "Audi S1", "Porsche 1.6"):
            with self.subTest(title=title):
                self.assertEqual(specs({"title": title, "country": "GB"}),
                                 {"bhp": None, "bhp_estimated": False, "drive": ""})

    def test_conflicting_or_modified(self):
        for description in ("Originally 118 bhp, now 190 bhp", "Honda conversion", "Stage 2"):
            self.assertIsNone(specs({"title": "Lotus Elise S1", "description": description})["bhp"])
        self.assertIsNone(specs({"title": "Lotus Elise S1 111R"})["bhp"])

    def test_steering(self):
        for side, phrases in (("LHD", ["L.H.D.", "Linkslenker", "volant à gauche", "links gestuurd",
                                        "left hand drive", "guida a sinistra", "stuur links"]),
                              ("RHD", ["RHD", "rechtsgestuurd", "Right-hand drive", "Rechtslenker",
                                       "stuur aan de rechterkant", "volant à droite"]),
                              ("", ["geen RHD", "LHD / RHD", "left headlight", "UK import"])):
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(specs({"description": phrase})["drive"], side)
