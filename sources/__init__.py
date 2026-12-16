"""Registry of listing sources. Every sources/<key>.py module that defines KEY and search() is picked up."""
import importlib
import pkgutil
import traceback

from .base import FetchError, SearchResult, apply_filters  # noqa: F401

COUNTRY_NAMES = {
    "NL": "Netherlands", "BE": "Belgium", "DE": "Germany", "LU": "Luxembourg", "FR": "France",
    "AT": "Austria", "CH": "Switzerland", "IT": "Italy", "ES": "Spain", "GB": "United Kingdom",
}

SOURCES = {}
for _m in pkgutil.iter_modules(__path__):
    if _m.name in ("base",) or _m.name.startswith("_"):
        continue
    try:
        mod = importlib.import_module(f"{__name__}.{_m.name}")
        if hasattr(mod, "KEY") and hasattr(mod, "search"):
            SOURCES[mod.KEY] = mod
    except Exception:
        traceback.print_exc()


def describe():
    return [{"key": m.KEY, "name": m.NAME, "countries": m.COUNTRIES, "kind": getattr(m, "KIND", ""),
             "notes": getattr(m, "NOTES", "")} for m in SOURCES.values()]
