"""Temporary: the eBay source against the live API. Prints public ad data only."""
import json

from sources import ebay

for model in ("Elise", "Exige"):
    r = ebay.search({"make": "Lotus", "model": model}, ebay.COUNTRIES, 20)
    print("SEARCH", model, len(r.listings), r.total, r.complete, r.unavailable_countries)
    for row in r.listings:
        print("ROW", json.dumps(dict(row, watch=model)))
