"""Temporary: run the new sources once on a GitHub runner and print what they return. Writes nothing to the data branch."""
import os, sys, time, shutil, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.getcwd())
import sources
KEYS = [k for k in (os.environ.get("KEYS") or "").split() if k] or list(sources.SOURCES)
CAR = {"make": "Lotus", "model": "Elise", "filters": {}, "results": True}
ALL = list(sources.COUNTRY_NAMES)

def run(key):
    m = sources.SOURCES[key]; t = time.time()
    try:
        r = m.search(dict(CAR), [c for c in ALL if c in m.COUNTRIES], 20)
        rows = r.listings
        states = {}
        for x in rows:
            s = x.get("sale_state") or ("auction" if x.get("auction") else "ad")
            states[s] = states.get(s, 0) + 1
        fill = {f: sum(bool(x.get(f)) for x in rows) for f in ("price", "year", "mileage", "image", "country", "color", "power", "gear", "fuel", "listed_at", "sale_at")}
        head = f"OK     {key:20} {len(rows):3} rows {states} complete={r.complete} total={r.total} {time.time()-t:.1f}s  {fill if rows else ''}"
        body = [f"         {x['id'][:40]} | {x['title'][:40]} | {(x['version'] or '')[:50]} | {x['price']} {x['currency']} | {x['year']} | {x['mileage']} km | {x['country']} | {x['url'][:110]}" for x in rows[:4]]
        return key, bool(rows), "\n".join([head] + body)
    except Exception as e:
        extra = "" if isinstance(e, sources.base.FetchError) else traceback.format_exc()[-900:]
        return key, False, f"{type(e).__name__[:6]:6} {key:20} {e} {time.time()-t:.1f}s {extra}"

out = list(ThreadPoolExecutor(6).map(run, KEYS))
for _, _, s in out: print(s, flush=True)
# Keep only the pages of sources that returned nothing, so their parser can be fixed.
d = os.environ.get("OT_DUMP_DIR")
if d and os.path.isdir(d):
    keep = {sources.base.slug(sources.SOURCES[k].NAME) + ".html" for k, ok, _ in out if not ok}
    for f in os.listdir(d):
        if f not in keep: os.remove(os.path.join(d, f))
    print("dumps:", sorted(os.listdir(d)))
