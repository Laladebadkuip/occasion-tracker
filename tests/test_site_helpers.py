"""Shared page helpers, offline."""
import datetime
import io
import unittest
import urllib.error
from email.message import Message
from unittest.mock import patch

from sources import _site
from sources.base import BlockedError, FetchError, LayoutError


def day(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


class Reply(io.BytesIO):
    def __init__(self, body, content_type="text/html"):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type


class SiteHelpersTest(unittest.TestCase):
    def test_money(self):
        for label, want in (("34 900 €", (34900, "EUR")), ("£12,950", (12950, "GBP")), ("149.900 kr.", (149900, "DKK")),
                            ("11 780 000 Ft", (11780000, "HUF")), ("129 900 PLN", (129900, "PLN")),
                            ("€ 1.950,00", (1950, "EUR")), ("POA", (None, "DKK"))):
            self.assertEqual(_site.money(label, "DKK"), want, label)

    def test_dates(self):
        for label, want in (("Date: 28th Nov, 2026 9:30", "2026-11-28 09:30"), ("30 december 2026", "2026-12-30 12:00"),
                            ("2026-12-05T18:00:00Z", "2026-12-05 18:00"), ("17/02/2027", "2027-02-17 12:00"),
                            ("December 5, 2026", "2026-12-05 12:00"), ("5. März 2026", "2026-03-05 12:00"),
                            ("12 août 2026 à 20:15", "2026-08-12 20:15")):
            self.assertEqual(day(_site.when(label)), want, label)
        for label in ("", None, "Lot 12", "31 feb 2026"):
            self.assertIsNone(_site.when(label))

    def test_charset_and_refusals(self):
        with patch("urllib.request.urlopen", return_value=Reply("<meta charset=windows-1251>Лотус".encode("cp1251"))):
            self.assertIn("Лотус", _site.fetch("https://example.org", "Example"))
        with patch("urllib.request.urlopen", return_value=Reply(b"<title>Just a moment...</title>")):
            with self.assertRaises(BlockedError):
                _site.fetch("https://example.org", "Example")
        for code, kind, message in ((403, BlockedError, "Blocked by Example (HTTP 403)"),
                                    (500, FetchError, "Example returned HTTP 500")):
            error = urllib.error.HTTPError("https://example.org", code, "", Message(), None)
            with patch("urllib.request.urlopen", side_effect=error), self.assertRaises(kind) as caught:
                _site.fetch("https://example.org", "Example")
            self.assertEqual(str(caught.exception), message)

    def test_bot_checks_seen_on_the_sites_are_reported_as_blocked(self):
        for page in (b"<noscript>we need to verify that you're not a robot.</noscript>",
                     b"<div>Your browser could not complete the automatic check.</div>"):
            with patch("urllib.request.urlopen", return_value=Reply(page)), self.assertRaises(BlockedError):
                _site.fetch("https://example.org", "Example")

    def test_second_copy_of_a_card_does_not_lose_the_price(self):
        full = _site.make_listing("x", "1", "u", "Lotus Elise", 28990)
        bare = _site.make_listing("x", "1", "u", "Lotus Elise", None)
        for rows in ([full, bare], [bare, full]):
            self.assertEqual([r["price"] for r in _site.result("Example", rows, recognised=2).listings], [28990])

    def test_half_a_page_is_an_error(self):
        reply = Reply(b"<html>half")
        reply.headers["Content-Length"] = "5000"
        with patch("urllib.request.urlopen", return_value=reply), self.assertRaises(FetchError):
            _site.fetch("https://example.org", "Example")

    def test_years(self):
        for label, year in (("2003 Lotus Elise", 2003), ("20500 miles", None), ("19900€", None), ("05/2004", 2004),
                            ("февруари 1992г.", 1992), (None, None)):
            self.assertEqual(_site.year_of(label), year, label)

    def test_unknown_layout_is_not_an_empty_result(self):
        with self.assertRaises(LayoutError):
            _site.result("Example", [], recognised=0)
        self.assertEqual(_site.result("Example", [], recognised=3).listings, [])

    def test_lots(self):
        lot = _site.make_lot("x", "1", "https://example.org/1", "Lotus Elise", state="upcoming")
        self.assertEqual((lot["auction"], lot["price"], lot["price_type"]), (1, None, ""))
        self.assertNotIn("auction", _site.make_listing("x", "1", "u", "Lotus Elise", 5))


if __name__ == "__main__":
    unittest.main()
