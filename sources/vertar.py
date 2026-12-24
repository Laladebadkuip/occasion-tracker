"""Vertar, a UK dealer marketplace, read through its free public MCP server (no account or key).

Vertar's terms forbid scraping its web pages, so this module only talks to the MCP endpoint.
"""
import http.client
import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from exterior import explicit_paint

from ._cardscan import MILES_TO_KM
from .base import (BlockedError, FetchError, LayoutError, SearchResult, make_listing, matches_text,
                   parse_listed_date, polite_sleep, slug)

KEY = "vertar"
NAME = "Vertar"
COUNTRIES = ["GB"]
KIND = "aggregator"
NOTES = "UK dealer cars through Vertar's public connection for apps; reserved and price-on-request cars are left out."
BASE = "https://vertar.com"
LINK = BASE + "/lotus/elise"
DETAILS = False  # its terms forbid reading the pages
ENDPOINT = BASE + "/mcp"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
PROTOCOL = "2025-06-18"
PAGE = 20  # the server's maximum
TIMEOUT = 25
MAX_BYTES = 2_000_000


def _message(response, ident):
    """The JSON-RPC message with this id, from a plain JSON reply or an event stream."""
    stream = "text/event-stream" in (response.headers.get("Content-Type") or "")
    data, size, deadline = [], 0, time.monotonic() + TIMEOUT
    while True:
        # An event stream may stay open after the answer, so it is read line by line.
        chunk = response.readline(MAX_BYTES + 1) if stream else response.read(MAX_BYTES + 1)
        size += len(chunk)
        if size > MAX_BYTES or time.monotonic() > deadline:
            raise FetchError(f"{NAME}: the reply was too large or too slow")
        line = chunk.decode("utf-8", "replace")
        if stream and line.startswith("data:"):
            data.append(line[5:].strip())
        elif not stream or not line.strip():  # the whole JSON body, or the end of an event
            try:
                message = json.loads("\n".join(data) if stream else line)
            except ValueError:
                message = None
            if isinstance(message, dict) and message.get("id") == ident:
                return message
            if not stream or not chunk:
                raise FetchError(f"{NAME}: no readable answer in the reply")
            data = []


def _post(headers, method, params=None, ident=None):
    """Send one request (with an id) or notification (without). Returns the result and the session id."""
    body = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        body["params"] = params
    if ident is not None:
        body["id"] = ident
    request = urllib.request.Request(ENDPOINT, json.dumps(body).encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            session = response.headers.get("Mcp-Session-Id")
            if ident is None:
                return None, session
            message = _message(response, ident)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403, 429, 503):
            raise BlockedError(f"Blocked by {NAME} (HTTP {error.code})") from error
        raise FetchError(f"{NAME} returned HTTP {error.code}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise FetchError(f"Could not reach {NAME} ({type(error).__name__})") from error
    if message.get("error") or not isinstance(message.get("result"), dict):
        error = message.get("error")
        detail = error.get("message") if isinstance(error, dict) else None
        raise FetchError(f"{NAME}: {str(detail or 'the request failed')[:100]}")
    return message["result"], session


def _connect():
    """Open an MCP session and return the headers for the calls that follow."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "User-Agent": USER_AGENT}
    result, session = _post(headers, "initialize", {
        "protocolVersion": PROTOCOL, "capabilities": {},
        "clientInfo": {"name": "occasion-tracker", "version": "1.0"}}, ident=1)
    if session:
        headers["Mcp-Session-Id"] = session
    headers["MCP-Protocol-Version"] = str(result.get("protocolVersion") or PROTOCOL)
    _post(headers, "notifications/initialized")
    return headers


def _search_cars(headers, arguments, ident):
    """One search_cars call: (cars, total_matching)."""
    result, _ = _post(headers, "tools/call", {"name": "search_cars", "arguments": arguments}, ident)
    if result.get("isError"):
        raise FetchError(f"{NAME}: the search failed")
    payload = result.get("structuredContent")
    if payload is None:
        for part in result.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "text":
                try:
                    payload = json.loads(part.get("text") or "")
                    break
                except ValueError:
                    continue
    cars, total = (payload.get("cars"), payload.get("total_matching")) if isinstance(payload, dict) else (None, None)
    if not isinstance(cars, list) or type(total) is not int:
        raise LayoutError(f"{NAME}: the reply has no car list")
    return cars, total


def _text(value):
    return value if isinstance(value, str) else ""


def _number(value):
    return value if type(value) in (int, float) and value > 0 else None


def read_car(raw):
    """(slug, listing fields) of one car, or None when it cannot be read."""
    if not isinstance(raw, dict) or "price_gbp" not in raw:
        return None
    url, name, price = _text(raw.get("url")), _text(raw.get("name")), raw["price_gbp"]
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    ident = parts.path.rstrip("/").split("/")[-1]
    if not (name and isinstance(raw.get("status"), str) and (price is None or _number(price))
            and parts.scheme == "https" and parts.netloc == "vertar.com"
            and parts.path.startswith("/for-sale/") and ident != "for-sale"):
        return None
    miles, year, photo = _number(raw.get("mileage")), _number(raw.get("year")), _text(raw.get("photo"))
    # Paint is often at the end of the address. Words from the car's name are never read as paint.
    words = set(slug(name).split("-"))
    paint = " ".join(w for w in ident.split("-") if w not in words)
    return ident, dict(
        url=url, title=name, price=price and int(price), currency="GBP", country="GB",
        mileage=None if miles is None else round(miles * MILES_TO_KM), year=year and int(year),
        gear=_text(raw.get("gearbox")), image=photo if photo.startswith("https://") else None,
        city=_text(raw.get("location")), seller=_text(raw.get("dealer")),
        listed_at=parse_listed_date(_text(raw.get("listed"))), url_color=paint if explicit_paint(paint) else None)


def search(car, countries, max_pages):
    if "GB" not in countries:
        return SearchResult([], 0, True)
    arguments = {"make": car["make"], "limit": PAGE, "sort": "price-asc"}
    if car.get("model"):
        arguments["model"] = car["model"]
    headers = _connect()
    listings, seen, total, highest = [], set(), None, 0
    complete, unread = False, False
    for number in range(max(1, max_pages)):
        if number:
            polite_sleep()
        cars, matching = _search_cars(headers, arguments, number + 2)
        total = matching if total is None else total
        before = len(seen)
        for raw in cars:
            row = read_car(raw)
            if not row:
                unread = True
                continue
            ident, fields = row
            highest = max(highest, fields["price"] or 0)
            if ident in seen:
                continue
            seen.add(ident)
            if raw["status"] == "available" and fields["price"] and matches_text(car, fields["title"]):
                listings.append(make_listing(KEY, ident, **fields))
        if len(cars) >= matching:
            complete = True
            break
        if len(seen) == before or not highest:
            break
        # There is no page number. price_min includes its value, so cars at that price repeat and are skipped.
        arguments["price_min"] = highest
    if unread and not seen:
        raise LayoutError(f"{NAME}: no car in the reply could be read")
    # An unread car may be one the tracker already knows, so it must not count as sold.
    return SearchResult(listings, total, complete and not unread)
