"""Temporary: what eBay's API really answers. Prints public ad data only, never the key."""
import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from sources import ebay

key = ebay.token()
print("TOKEN ok")


def get(url, c):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=ebay._headers(key, c)), timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"http": e.code, "body": e.read(300).decode("utf-8", "replace")}


def find(c, q, cat=None, extra="", **more):
    p = {"q": q, "limit": 50, "filter": "buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD}" + extra, **more}
    if cat:
        p["category_ids"] = cat
    return get(ebay.API + "?" + urllib.parse.urlencode(p), c)


def check(c):
    out = []
    say = lambda *a: out.append(" ".join(str(x) for x in ("SEARCH", c, *a)))
    for q in ("Volkswagen", "Fiat", "Lotus"):
        for cat in ("9801", "9800"):
            d = find(c, q, cat)
            say("cat", cat, q, "total", d.get("total"), d.get("http"), d.get("body"), [r["title"][:40] for r in (d.get("itemSummaries") or [])[:2]])
    d = get("https://api.ebay.com/commerce/taxonomy/v1/get_default_category_tree_id?marketplace_id=EBAY_" + c, c)
    tree = d.get("categoryTreeId")
    say("tree", d)
    for cat in ("9800", "9801"):
        t = get(f"https://api.ebay.com/commerce/taxonomy/v1/category_tree/{tree}/get_category_subtree?category_id={cat}", c)
        node = t.get("categorySubtreeNode") or {}
        say("subtree", cat, (node.get("category") or {}).get("categoryName"), t.get("http"), t.get("body"),
            [(n["category"]["categoryId"], n["category"]["categoryName"]) for n in node.get("childCategoryTreeNodes") or []][:12])
    cur = ebay.CURRENCIES.get(c, "EUR")
    low = 15000 if cur == "PLN" else 5000
    for q in ("Lotus Elise", "Lotus Exige"):
        for place in (f",itemLocationCountry:{c}", ""):
            d = find(c, q, None, f",price:[{low}],priceCurrency:{cur}{place}")
            say("dear", q, "here" if place else "anywhere", d.get("total"), d.get("http"), d.get("body"))
            for r in (d.get("itemSummaries") or [])[:12]:
                say("  AD", r["title"][:70], r.get("price", {}).get("value"), r.get("itemLocation", {}).get("country"), r.get("buyingOptions"), [(x["categoryId"], x.get("categoryName")) for x in r.get("categories") or []])
    return out


with ThreadPoolExecutor(3) as ex:
    for lines in ex.map(check, [c for c in ebay.COUNTRIES if c != "GB"]):
        print("\n".join(lines))
d = find("GB", "Lotus Exige", "9801")
for r in d.get("itemSummaries") or []:
    print("SEARCH GB exige", r["title"], r["price"]["value"], [x["categoryId"] for x in r["categories"]])
