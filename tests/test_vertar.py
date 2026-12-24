import io
import json
import unittest
import urllib.error
from email.message import Message
from unittest.mock import patch

from sources import vertar
from sources.base import BlockedError, FetchError, LayoutError

EXIGE = {"make": "Lotus", "model": "Exige"}


def car(slug="lotus-exige-s-2007-white", price=30000, **changes):
    return dict({"name": "Lotus Exige S", "year": 2007, "mileage": 10000, "gearbox": "Manual", "price_gbp": price,
                 "status": "available", "listed": "2026-11-05", "dealer": "Hilton & Moss",
                 "location": "Bishop's Stortford", "photo": "https://images.vertar.com/for-sale/a_card.webp",
                 "url": f"https://vertar.com/for-sale/{slug}?utm_source=mcp"}, **changes)


class Reply(io.BytesIO):
    def __init__(self, body=b"", **headers):
        super().__init__(body)
        self.headers = Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


class Server:
    """Stands in for urlopen: the MCP handshake, then one search answer per tools/call."""

    def __init__(self, *answers, sse=False, session="abc"):
        self.answers, self.sse, self.session = list(answers), sse, session
        self.requests, self.bodies = [], []

    def __call__(self, request, timeout):
        body = json.loads(request.data)
        self.requests.append(request)
        self.bodies.append(body)
        if "id" not in body:
            return Reply()
        if body["method"] == "initialize":
            result = {"protocolVersion": "2025-03-26", "capabilities": {}}
        else:
            result = self.answers.pop(0)
            if isinstance(result, Exception):
                raise result
        message = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}, indent=1)
        headers = {"Content_Type": "application/json"}
        if self.sse:
            headers["Content_Type"] = "text/event-stream"
            other = 'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
            message = ": ping\n\n" + other + "".join(f"data: {line}\n" for line in message.split("\n")) + "\n"
        if body["method"] == "initialize" and self.session:
            headers["Mcp_Session_Id"] = self.session
        return Reply(message.encode(), **headers)


def answer(*cars, total=None):
    payload = {"total_matching": len(cars) if total is None else total, "cars": list(cars)}
    return {"content": [{"type": "text", "text": json.dumps(payload)}]}


class VertarTests(unittest.TestCase):
    def search(self, *answers, max_pages=5, criteria=EXIGE, **server):
        self.server = Server(*answers, **server)
        with patch("sources.vertar.urllib.request.urlopen", self.server), patch("sources.vertar.polite_sleep"):
            return vertar.search(criteria, ["GB"], max_pages)

    def test_maps_the_fields(self):
        result = self.search(answer(car()))
        row = result.listings[0]
        self.assertEqual(
            {k: row[k] for k in ("id", "title", "price", "currency", "mileage", "year", "gear", "country", "city",
                                 "seller", "color", "url", "image")},
            {"id": "vertar:lotus-exige-s-2007-white", "title": "Lotus Exige S", "price": 30000, "currency": "GBP",
             "mileage": 16093, "year": 2007, "gear": "Manual", "country": "GB", "city": "Bishop's Stortford",
             "seller": "Hilton & Moss", "color": "White", "url": car()["url"], "image": car()["photo"]})
        self.assertIsNotNone(row["listed_at"])
        self.assertEqual((result.total, result.complete), (1, True))

    def test_empty_fields_and_paint_words(self):
        bare = car("lotus-exige-cup-r", year=None, mileage=None, gearbox=None, photo=None, dealer=None,
                   location=None, listed=None)
        row = self.search(answer(bare)).listings[0]
        self.assertEqual((row["year"], row["mileage"], row["gear"], row["image"], row["listed_at"]),
                         (None, None, "", None, None))
        self.assertNotIn("color", row)
        red = car("lotus-exige-s-2000-calypso-red-manual")
        self.assertEqual(self.search(answer(red)).listings[0]["color"], "Red")
        trim = car("lotus-exige-s-red-interior")
        self.assertNotIn("color", self.search(answer(trim)).listings[0])

    def test_leaves_out_reserved_sold_priceless_and_other_cars(self):
        result = self.search(answer(car("a", status="deposit_taken"), car("b", status="sold"), car("c", None),
                                    car("d", name="Lotus Elise S"), car("e")))
        self.assertEqual([r["id"] for r in result.listings], ["vertar:e"])
        self.assertTrue(result.complete)

    def test_pages_by_price(self):
        result = self.search(answer(car("a", 30000), car("b", 40000), total=3),
                             answer(car("b", 40000), car("c", 50000), total=2))
        self.assertEqual([r["id"] for r in result.listings], ["vertar:a", "vertar:b", "vertar:c"])
        self.assertEqual((result.total, result.complete), (3, True))
        first, second = [b["params"]["arguments"] for b in self.server.bodies[2:]]
        self.assertEqual(first, {"make": "Lotus", "model": "Exige", "limit": 20, "sort": "price-asc"})
        self.assertEqual(second, dict(first, price_min=40000))

    def test_stops_without_progress_or_at_the_page_limit(self):
        same = answer(car("a"), total=30)
        self.assertFalse(self.search(same, same).complete)
        self.assertEqual(len(self.server.bodies), 4)
        result = self.search(same, max_pages=0)
        self.assertEqual((len(result.listings), result.complete), (1, False))

    def test_wire_format_with_json_and_event_streams(self):
        for sse in (False, True):
            structured = {"structuredContent": {"total_matching": 1, "cars": [car()]}}
            self.assertEqual(len(self.search(structured, sse=sse).listings), 1)
        self.assertEqual([b["method"] for b in self.server.bodies],
                         ["initialize", "notifications/initialized", "tools/call"])
        first, *later = self.server.requests
        self.assertEqual((first.full_url, first.get_method()), ("https://vertar.com/mcp", "POST"))
        self.assertEqual(first.get_header("User-agent"), vertar.USER_AGENT)
        self.assertEqual(first.get_header("Accept"), "application/json, text/event-stream")
        self.assertEqual(first.get_header("Content-type"), "application/json")
        self.assertIsNone(first.get_header("Mcp-session-id"))
        for request in later:
            self.assertEqual((request.get_header("Mcp-session-id"), request.get_header("Mcp-protocol-version")),
                             ("abc", "2025-03-26"))
        self.search(answer(), session=None)
        self.assertIsNone(self.server.requests[-1].get_header("Mcp-session-id"))

    def test_nothing_found(self):
        result = self.search(answer())
        self.assertEqual((result.listings, result.total, result.complete), ([], 0, True))
        self.assertEqual(vertar.search(EXIGE, ["NL"], 1).listings, [])

    def test_failures(self):
        def http(code):
            return urllib.error.HTTPError(vertar.ENDPOINT, code, "no", {}, None)
        with self.assertRaisesRegex(BlockedError, r"Blocked by Vertar \(HTTP 403\)"):
            self.search(http(403))
        for bad in (http(500), urllib.error.URLError("down"), {"isError": True, "content": []}):
            with self.assertRaises(FetchError):
                self.search(bad)
        for bad in ({"content": [{"type": "text", "text": "hello"}]}, {"structuredContent": {"cars": []}},
                    answer({"title": "new shape"}), answer(car(url="https://example.com/for-sale/x"))):
            with self.assertRaises(LayoutError):
                self.search(bad)

    def test_one_malformed_car_is_skipped(self):
        result = self.search(answer(None, car("a")))
        self.assertEqual((len(result.listings), result.complete), (1, False))


if __name__ == "__main__":
    unittest.main()
