"""Auction lots and past results: storage, statistics, status and export, without network access."""
import json
import os
import tempfile
import time
import types
import unittest

import collect
import server
import sources
from sources.base import SearchResult, make_listing

DAY = 86400
CAR = 1734000000000
LOTS = []
ASKED = []


def lot(key, price, state, at, **extra):
    return make_listing("house", key, f"https://house.test/{key}", "Lotus Elise", price, year=2001, country="GB",
                        currency="GBP", auction=True, sale_state=state, sale_at=at, **extra)


def _house(car, countries, max_pages):
    ASKED.append(car.get("results"))
    return SearchResult(list(LOTS), None, True)


def _shop(car, countries, max_pages):
    return SearchResult([make_listing("shop", "1", "https://shop.test/1", "Lotus Elise", 30000, country="NL"),
                         make_listing("shop", "2", "https://shop.test/2", "Lotus Elise", None, country="NL")], 2, True)


def _module(key, search, country, kind):
    return types.SimpleNamespace(KEY=key, NAME=key.title(), COUNTRIES=[country], KIND=kind, NOTES="", search=search)


class AuctionTest(unittest.TestCase):
    def setUp(self):
        self._orig = dict(sources.SOURCES)
        self.addCleanup(lambda: (sources.SOURCES.clear(), sources.SOURCES.update(self._orig)))
        sources.SOURCES.clear()
        sources.SOURCES.update(house=_module("house", _house, "GB", "auction"),
                               shop=_module("shop", _shop, "NL", "marketplace"))
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "config.json"), "w") as f:
            json.dump({"interval": "hour", "cars": [{"id": CAR, "make": "Lotus", "model": "Elise",
                                                     "countries": ["NL", "GB"], "sources": ["house", "shop"],
                                                     "filters": {}}]}, f)
        self.now = time.time()
        LOTS[:] = [lot("up", 14000, "upcoming", self.now + 9 * DAY, price_type="estimate", estimate="£14,000 - £16,000"),
                   lot("nobid", None, "live", self.now + DAY),
                   lot("past", 12075, "sold", self.now - 200 * DAY, price_type="sold"),
                   lot("secret", None, "sold", self.now - 20 * DAY),
                   lot("old", 9000, "sold", self.now - 400 * DAY, price_type="sold")]
        ASKED.clear()

    def scan(self):
        collect.main(["--data", self.dir, "--force"])
        with open(os.path.join(self.dir, "state.json")) as f:
            state = json.load(f)
        return state, {r["id"].split(":", 1)[1]: r for r in state["listings"][str(CAR)] if r["source"] == "house"}

    def test_lots_and_results(self):
        state, rows = self.scan()
        self.assertEqual(set(rows), {"up", "nobid", "past", "secret"})  # a result older than a year is left out
        self.assertEqual([rows[k]["active"] for k in ("up", "nobid", "past", "secret")], [1, 1, 0, 0])
        self.assertEqual((rows["up"]["auction"], rows["up"]["price_type"], rows["up"]["estimate"]),
                         (1, "estimate", "£14,000 - £16,000"))
        self.assertIsNone(rows["nobid"]["price"])
        self.assertIsNone(rows["nobid"]["price_eur"])
        self.assertEqual(rows["past"]["price_eur"], round(12075 * server.TO_EUR["GBP"]))

    def test_regular_ads_stay_clean(self):
        state, _ = self.scan()
        shop = [r for r in state["listings"][str(CAR)] if r["source"] == "shop"]
        self.assertEqual(len(shop), 1)  # an ordinary ad still needs a price
        self.assertNotIn("auction", shop[0])

    def test_market_price_ignores_bids_and_estimates(self):
        car = self.scan()[0]["cars"][0]
        self.assertEqual((car["active"], car["median_price"], car["min_price"]), (3, 30000, 30000))

    def test_a_sold_lot_leaves_the_stock(self):
        self.scan()
        LOTS[:] = [lot("up", 15500, "sold", self.now, price_type="sold")]
        state, rows = self.scan()
        self.assertEqual((rows["up"]["active"], rows["up"]["price"], rows["up"]["sale_state"]), (0, 15500, "sold"))
        status = {s["key"]: s for s in state["cars"][0]["source_status"]}["house"]
        self.assertEqual((status["state"], status["count"], status["past"]), ("empty", 0, 3))
        self.assertIn("3 past results", status["message"])

    def test_full_year_is_read_once_a_day(self):
        self.scan()
        self.scan()
        self.assertEqual(ASKED, [True, False])

    def test_first_bid_becomes_the_first_price(self):
        self.scan()
        LOTS[:] = [lot("nobid", 8000, "live", self.now + DAY, price_type="bid")]
        _, rows = self.scan()
        self.assertEqual((rows["nobid"]["price"], rows["nobid"]["first_price"]), (8000, 8000))

    def test_older_auction_ads_get_the_tag(self):
        self.scan()
        con = server.db()
        con.execute("UPDATE listings SET auction=0, version='Auction (estimate) 111S' WHERE source='shop'")
        con.execute("DELETE FROM settings WHERE key='auctions_tagged'")
        con.commit()
        con.close()
        server.init_db()
        con = server.db()
        row = con.execute("SELECT auction, price_type FROM listings WHERE source='shop'").fetchone()
        con.close()
        self.assertEqual(tuple(row), (1, "estimate"))


if __name__ == "__main__":
    unittest.main()
