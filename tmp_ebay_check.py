"""Temporary: what eBay's API really answers. Prints public ad data only, never the key."""
import collections
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from sources import ebay


def why(req):
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


try:
    key = ebay.token()
    print("TOKEN ok")
except Exception as e:
    print("TOKEN failed", e)
    import base64
    auth = base64.b64encode(f"{os.environ['EBAY_CLIENT_ID']}:{os.environ['EBAY_CLIENT_SECRET']}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"}).encode()
    s, d = why(urllib.request.Request(ebay.TOKEN_URL, body, {"Authorization": "Basic " + auth,
                                                             "Content-Type": "application/x-www-form-urlencoded"}))
    print("REASON", s, d.get("error"), d.get("error_description"))
    raise SystemExit
names = collections.Counter()
for c in ebay.COUNTRIES:
    for label, cat, flt in (("cars", "9801", f",itemLocationCountry:{c}"), ("cars, any place", "9801", ""), ("no category", "", f",itemLocationCountry:{c}")):
        q = {"q": "Lotus Elise", "limit": 200 if label == "cars" else 1, "fieldgroups": "EXTENDED",
             "filter": "buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD}" + flt}
        if cat:
            q["category_ids"] = cat
        s, d = why(urllib.request.Request(ebay.API + "?" + urllib.parse.urlencode(q), headers=ebay._headers(key, c)))
        print("SEARCH", c, label, s, "total", d.get("total"), [(e.get("errorId"), e.get("message")) for e in (d.get("errors") or []) + (d.get("warnings") or [])])
        if label != "cars":
            continue
        for n, row in enumerate(d.get("itemSummaries") or []):
            car = ebay.parse({"make": "Lotus", "model": "Elise"}, row, c)
            print("  AD", c, "kept" if car else "DROPPED", row.get("title"), "|", (row.get("price") or {}), row.get("buyingOptions"),
                  row.get("itemLocation"), [x.get("categoryId") for x in row.get("categories") or []])
            if car and n < 12:
                s2, item = why(urllib.request.Request(ebay.ITEM + urllib.parse.quote(row["itemId"], safe=""), headers=ebay._headers(key, c)))
                print("    ITEM", s2, ebay.details(item, c), [(a.get("name"), a.get("value")) for a in item.get("localizedAspects") or []][:30],
                      [e.get("message") for e in item.get("errors") or []])
