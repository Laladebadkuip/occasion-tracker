"""Temporary: the eBay source against the live API. Prints public ad data only."""
from sources import ebay

key = ebay.token()
for c, site in ebay.SITES.items():
    q = ebay.urllib.parse.urlencode({"category_ids": "9801", "q": "Volkswagen", "limit": 3,
        "filter": "buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD},itemLocationCountry:" + c})
    d = ebay._read(ebay.API + "?" + q, key, c if ebay._read.__code__.co_varnames[2] == "country" else site)
    print("SEARCH VW", c, "via", site, d.get("total"), d.get("warnings"), [(r["title"][:40], r["itemLocation"].get("country")) for r in d.get("itemSummaries") or []])
for model in ("Elise", "Exige"):
    r = ebay.search({"make": "Lotus", "model": model}, ebay.COUNTRIES, 20)
    print("SEARCH", model, len(r.listings), r.total, r.complete, r.unavailable_countries, sorted({x["country"] for x in r.listings}))
