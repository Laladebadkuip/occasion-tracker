import os
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

import classify
import elise_text
import server
import vehicle_specs
from sources import SOURCES, autouncle
from sources.base import make_listing


def sort(version, year=None, power="", title="Lotus Exige", hint=""):
    ad = classify.classify("Lotus", "Exige", dict(title=title, version=version, year=year, power=power, series_hint=hint))
    return ad["series"], ad["group"]


def spec(version, year=None, **more):
    ad = dict(make="Lotus", model="Exige", title="Lotus Exige", version=version, year=year, **more)
    ad.update(classify.classify("Lotus", "Exige", ad))
    return vehicle_specs.specs(ad)


class ExigeVersionTest(unittest.TestCase):
    def check(self, cases):
        for version, year, power, expected in cases:
            with self.subTest(version=version, year=year, power=power):
                self.assertEqual(sort(version, year, power), expected)

    def test_series_1(self):
        self.check((("S1 - Rover VHPD-Version", 2001, "133 kW (181 hp)", ("S1", "ex1-std")),
                    ("192 PK", 2000, "192 PK (141 kW)", ("S1", "ex1-190")),
                    ("S1 190 RHD", 2000, "", ("S1", "ex1-190")),
                    ("Honda K20", 2000, "", ("S1", "ex1-other")),
                    ("", 2000, "181 kW (246 hp)", ("S1", "ex1-other")),
                    ("", 2001, "", ("S1", "ex1-other"))))

    def test_series_2(self):
        self.check((("1.8-16V MK II", 2004, "141 kW (192 hp)", ("S2", "ex2-na")),
                    ("S2", 2005, "", ("S2", "ex2-na")),
                    ("1.8 Sports 2dr", 2008, "141 bhp", ("S2", "ex2-na")),
                    ("Lotus Exige S220", 2007, "162 kW (220 hp)", ("S2", "ex2-s")),
                    ("Exige S RHD supercharged", 2007, "", ("S2", "ex2-s")),
                    ("224 ch", 2009, "224 ch (164 kW)", ("S2", "ex2-s")),
                    ("S240 *Historie", 2008, "", ("S2", "ex2-240")),
                    ("S Performance 243cv", 2008, "", ("S2", "ex2-240")),
                    ("1.8 S", 2008, "178 kW (242 hp)", ("S2", "ex2-240")),
                    ("CUP260", 2009, "", ("S2", "ex2-cup")),
                    ("S2 Exige 240 CUP track spec", None, "", ("S2", "ex2-cup")),
                    ("S 240 type 72", 2010, "177 kW (240 hp)", ("S2", "ex2-ed")),
                    ("240R", 2005, "", ("S2", "ex2-ed")),
                    ("", 2006, "", ("S2", "ex2-other")),
                    ("Honda K20 Umbau", 2004, "200 hp", ("S2", "ex2-other")),
                    # A kit on a car from before the factory version.
                    ("S2 1.8 All.Cup 260cv", 2006, "192 hp", ("S2", "ex2-other")),
                    ("263 PS", 2006, "263 PS (193 kW)", ("S2", "ex2-other"))))

    def test_series_3(self):
        self.check((("S Roadster 3.5i V6 350", 2015, "258 kW (351 hp)", ("S3", "ex3-s")),
                    ("3.5L V6S", 2013, "", ("S3", "ex3-s")),
                    ("350 Sport *LF1 Edition*", 2015, "", ("S3", "ex3-s")),
                    ("Lf1 3.5 v6 350 sport 2dr", 2019, "", ("S3", "ex3-350")),
                    ("facelift 350 sport - 410 clutch", 2018, "", ("S3", "ex3-350")),
                    ("S V6 430Ch KOMOTEC", 2014, "", ("S3", "ex3-s")),
                    ("350 PS", 2014, "350 PS", ("S3", "ex3-s")),
                    ("350 PS", 2017, "350 PS", ("S3", "ex3-350")),
                    ("Sport 350 Komotec 430", 2016, "316 kW (430 hp)", ("S3", "ex3-350")),
                    ("S 3.5i V6 350", 2020, "", ("S3", "ex3-350")),
                    ("380 Sport", 2017, "", ("S3", "ex3-380")),
                    ("Sport 410", None, "", ("S3", "ex3-410")),
                    ("416 PS", 2020, "416 PS (305 kW)", ("S3", "ex3-410")),
                    ("S - Cup360 No10/50 - EX460", 2016, "460 hp", ("S3", "ex3-cup")),
                    ("V6 360cup 46/50 numérotée", 2016, "", ("S3", "ex3-cup")),
                    ("2 3.5 430 Cup", 2018, "", ("S3", "ex3-cup")),
                    ("430 ch", 2019, "430 ch (316 kW)", ("S3", "ex3-cup")),
                    ("Sport 420 Final Edition 460 HP Upgrade", 2021, "460 hp", ("S3", "ex3-final")),
                    ("Final Edition 390", 2022, "", ("S3", "ex3-final")),
                    ("S with KT 430 upgrade", 2019, "435 hp", ("S3", "ex3-other")),
                    ("V6 Komotec 460", None, "", ("S3", "ex3-other")),
                    ("", 2019, "", ("S3", "ex3-other"))))

    def test_evidence_outweighs_the_year(self):
        self.assertEqual(sort("Cup 260", 2013), ("S2", "ex2-cup"))
        self.assertEqual(sort("1.8", 2012, "192 hp"), ("S2", "ex2-na"))
        self.assertEqual(sort("Sport 350", 2017, title="Lotus Exige S2"), ("S3", "ex3-350"))
        # Late registrations of cars built until 2021, and years without any Exige.
        self.assertEqual(sort("", 2022, "416 PS"), ("S3", "ex3-410"))
        self.assertEqual(sort("", 1998), (None, None))
        self.assertEqual(sort(""), (None, None))
        estimated = lambda version, year: classify.classify_exige("Lotus Exige", version, year, "")["series_estimated"]
        self.assertTrue(estimated("", 2015))
        self.assertFalse(estimated("V6", 2015) or estimated("S2", 2005))

    def test_other_words_are_no_version(self):
        for version in ("Pilot Sport Cup 2 tyres", "Cup pack", "350 km", "S3"):
            with self.subTest(version=version):
                self.assertEqual(sort(version, 2019), ("S3", "ex3-other"))
        for version in ("S 2006", "S, Cup-Spoiler", "S Cup Sitze", "S sièges Cup", "S Pilot Sport Cup 2", "S 2 owners",
                        "S high performance"):
            with self.subTest(version=version):
                self.assertEqual(sort(version, 2008), ("S2", "ex2-s"))
        self.assertEqual(sort("S 3 eigenaren", 2014), ("S3", "ex3-s"))
        self.assertEqual(sort("S 350", 2014), ("S3", "ex3-s"))

    def test_page_offers_the_versions(self):
        series = classify.series_list("Lotus", "Exige")
        self.assertEqual([s["key"] for s in series], ["S1", "S2", "S3"])
        self.assertIn({"key": "ex3-410", "label": "Sport 410"}, series[2]["groups"])
        elise = {g["key"] for s in classify.series_list("Lotus", "Elise") for g in s["groups"]}
        self.assertFalse(elise & {g["key"] for s in series for g in s["groups"]})

    def test_similar_cars_are_hidden(self):
        words = classify.PRESETS["Lotus|Exige"]["exclude_match"]
        hidden = lambda text: any(w in f" {text} ".lower() for w in words)
        self.assertTrue(hidden("Lotus Exige 3-Eleven"))
        for text in ("Lotus Exige S unfallfrei", "Exige V6 Cup R spares package", "Lotus Exige schadevrij"):
            self.assertFalse(hidden(text), text)


class ExigePowerTest(unittest.TestCase):
    def test_factory_power(self):
        for version, year, bhp in (("S2", 2005, 189), ("S", 2007, 218), ("S 240", 2009, 240), ("Cup 260", 2009, 257),
                                   ("Cup 255", 2006, 252), ("V6 S", 2013, 345), ("Sport 410", 2019, 410),
                                   ("360 Cup", 2016, 355), ("Cup 430", 2019, 424), ("Cup 430 Final Edition", 2021, 430),
                                   ("Final Edition 390", 2022, 397), ("S1 190", 2000, 190),
                                   ("S1", 2000, None), ("Type 72", 2010, None), ("", 2019, None),
                                   ("S Komotec", 2014, None), ("S2 Honda K20", 2005, None)):
            with self.subTest(version=version):
                self.assertEqual(spec(version, year), {"bhp": bhp, "bhp_estimated": bhp is not None, "drive": ""})

    def test_kilowatts_shown_as_bhp(self):
        self.assertEqual(spec("1.8", 2008, power="141 bhp")["bhp"], 189)
        self.assertIsNone(spec("", 2017, power="189 hp")["bhp"])
        self.assertEqual(vehicle_specs.specs(dict(make="Lotus", model="Elise", title="Elise", power="141 bhp"))["bhp"], 141)

    def test_own_name_is_no_modification(self):
        self.assertEqual(vehicle_specs.advertised("Lovely Exige.", "Lotus Exige S"), {})
        for title in ("Lotus Elise", "Lotus Elise with Exige clam"):
            self.assertEqual(vehicle_specs.advertised("Exige clam.", title), {"skip_estimate": True})
        self.assertEqual(vehicle_specs.advertised("Komo-Tec Exige.", "Lotus Exige S"), {"skip_estimate": True})
        self.assertNotIn("skip_estimate", make_listing("seloc", "1", "https://x", "Exige S", 1, description="My Exige."))


class ExigePageTest(unittest.TestCase):
    def test_only_the_headline_names_the_version(self):
        page = """<h1>Lotus Exige</h1><h2>Sport 350</h2><meta property="og:title" content="Lotus Exige Cup 430 Komo-Tec">
                  <div data-testid="description">Quicker than a Sport 380 or an S2. Rechtslenker.</div>"""
        evidence = {}
        hint = elise_text.page_hint(page, "autoscout24", evidence)
        self.assertEqual(sort("", 2019, hint=hint), ("S3", "ex3-cup"))
        self.assertNotIn("380", hint)
        self.assertNotIn("s2", hint)
        self.assertEqual(evidence["drive"], "RHD")

    def test_scan_reads_the_page_of_a_recent_exige(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(server, "DB_PATH", os.path.join(tmp, "t.db")),
              patch.dict(SOURCES, {"autouncle": autouncle}, clear=True)):
            server.init_db()
            with closing(server.db()) as con:
                con.execute("INSERT INTO cars(id,make,model) VALUES(1,'Lotus','Exige')")
                ad = make_listing("autouncle", "1", "https://www.autouncle.fr/fr/d/1", "Lotus Exige", 90000, year=2019)
                server._store(con, 1, "autouncle", [ad], 1)
                with patch.object(elise_text, "fetch_hint", return_value="sport 410"):
                    elise_text.refresh_hints(con, 1)
                row = dict(con.execute("SELECT * FROM listings").fetchone())
                server.annotate_listing({"make": "Lotus", "model": "Exige"}, row)
        self.assertEqual((row["group"], row["bhp"], row["bhp_estimated"]), ("ex3-410", 410, True))


if __name__ == "__main__":
    unittest.main()
