"""collect.py end to end with a fake source and no network."""
import json
import os
import sys
import tempfile
import types
import unittest

import collect
import server
import sources
from sources.base import SearchResult, make_listing

PRICE = {"v": 30000}


def _fake_search(car, countries, max_pages):
    return SearchResult([make_listing("fake", "1", "https://example.test/1", "Lotus Elise", PRICE["v"], year=2004, country="NL"),
                         make_listing("fake", "2", "https://example.test/2", "Lotus Elise", 25000, currency="GBP", country="NL")],
                        2, True)


fake = types.SimpleNamespace(KEY="fake", NAME="Fake", COUNTRIES=["NL"], KIND="marketplace", NOTES="", search=_fake_search)


class T(unittest.TestCase):
    def setUp(self):
        self._orig = dict(sources.SOURCES)
        sources.SOURCES.clear()
        sources.SOURCES["fake"] = fake
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "config.json"), "w") as f:
            json.dump({"interval": "hour", "cars": [{"id": 1734000000000, "make": "Lotus", "model": "Elise",
                                                     "countries": ["NL"], "sources": ["fake"], "filters": {}}]}, f)

    def tearDown(self):
        sources.SOURCES.clear()
        sources.SOURCES.update(self._orig)

    def read(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return json.load(f)

    def test_flow(self):
        collect.main(["--data", self.dir])
        st = self.read("state.json")
        self.assertEqual(st["cars"][0]["active"], 2)
        self.assertEqual(len(st["listings"]["1734000000000"]), 2)
        PRICE["v"] = 28000
        collect.main(["--data", self.dir, "--force"])
        h = self.read("history/1734000000000.json")
        self.assertEqual(len(h["prices"]["fake:1"]), 2)
        self.assertGreaterEqual(len(h["snapshots"]), 2)
        # not due: no rescan, no rewrite
        before = os.path.getmtime(os.path.join(self.dir, "state.json"))
        collect.main(["--data", self.dir])
        self.assertEqual(before, os.path.getmtime(os.path.join(self.dir, "state.json")))
        # removing the car from config deletes it
        with open(os.path.join(self.dir, "config.json"), "w") as f:
            json.dump({"interval": "hour", "cars": []}, f)
        collect.main(["--data", self.dir])
        self.assertEqual(self.read("state.json")["cars"], [])


if __name__ == "__main__":
    unittest.main()
