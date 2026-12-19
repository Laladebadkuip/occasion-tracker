"""Temporary: run the real collector on a copy of the data branch, push nothing, and print a summary."""
import collections, json, subprocess, sys, time, os
for n in (1, 2):
    t = time.time()
    r = subprocess.run([sys.executable, "-u", "collect.py", "--data", "data", "--force"], capture_output=True, text=True)
    print(f"RUN {n}: exit {r.returncode} in {time.time()-t:.0f}s"); print(r.stdout[-1800:]); print(r.stderr[-2500:])
s = json.load(open("data/state.json")); car = s["cars"][0]; rows = s["listings"][str(car["id"])]
print({k: car[k] for k in ("active", "median_price", "min_price", "status_summary", "has_error")}, len(rows), "rows", round(os.path.getsize("data/state.json")/1024), "kB")
for x in sorted(car["source_status"], key=lambda x: (x["state"] or "", x["key"])): print(f"  {x['state']:8} {x['key']:20} {x['message']}")
new = json.load(open("static/meta.json"))
keys = {m["key"] for m in new["sources"] if m["link"]}
by = collections.defaultdict(list)
for r in rows:
    if r["source"] in keys or r.get("auction"): by[r["source"]].append(r)
for k, v in sorted(by.items()):
    print("##", k, len(v), {f: sum(bool(x.get(f)) for x in v) for f in ("active","price","year","mileage","image","color","bhp","drive","series","gear","fuel","city")})
    for x in v[:3]: print("    ", x["title"][:44], "|", x["version"][:40], "|", x["price"], x["currency"], x["price_eur"], "|", x["year"], x["mileage"], x["color"], x.get("bhp"), x.get("drive"), x.get("series"), x["country"], x["city"], "|", x["active"], x.get("sale_state"), x.get("price_type"), x.get("estimate"), x.get("sale_at") and time.strftime("%d %b %Y", time.gmtime(x["sale_at"])), "|", x["url"][:90])
