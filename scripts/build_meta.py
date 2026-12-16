"""Write static/meta.json: site list, countries and lookup tables the static page needs
before the first scan has produced state.json.   python scripts/build_meta.py"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import server  # noqa: E402
import sources  # noqa: E402

meta = {
    "countries": sources.COUNTRY_NAMES,
    "sources": sources.describe(),
    "fuels": server.FUELS,
    "gears": server.GEARS,
    "rates": server.TO_EUR,
}
out = os.path.join(ROOT, "static", "meta.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=1)
print("wrote", out)
