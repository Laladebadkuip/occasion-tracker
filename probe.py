import re, sys, os
sys.path.insert(0, os.getcwd())
from sources import autotrack as a, base
real = base.http_get
def spy(url, *x, **k):
    p = real(url, *x, **k); print("GET", url, len(p), re.findall(r"<title[^>]*>(.*?)</title>", p, re.S)[:1], "NEXT_DATA" in p, "__next_f" in p); print(re.sub(r"\s+", " ", re.sub(r"<(script|style|svg)\b.*?</\1>", "", p, flags=re.S))[:900]); return p
a.http_get = spy
try:
    r = a.search({"make": "Lotus", "model": "Elise", "filters": {}}, ["NL"], 20); print(len(r.listings), r.total, r.complete)
except Exception as e: print(type(e).__name__, e)
