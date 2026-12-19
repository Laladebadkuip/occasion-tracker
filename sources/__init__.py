"""Registry of listing sources. Every sources/<key>.py module that defines KEY and search() is picked up."""
import importlib
import pkgutil
import traceback
from urllib.parse import urlsplit

from .base import BlockedError, FetchError, LayoutError, SearchResult, apply_filters  # noqa: F401

COUNTRY_NAMES = {
    "NL": "Netherlands", "BE": "Belgium", "DE": "Germany", "LU": "Luxembourg", "FR": "France",
    "AT": "Austria", "CH": "Switzerland", "IT": "Italy", "ES": "Spain", "GB": "United Kingdom",
    "IE": "Ireland", "DK": "Denmark", "SE": "Sweden", "FI": "Finland", "PL": "Poland", "PT": "Portugal",
    "HU": "Hungary", "RO": "Romania", "BG": "Bulgaria", "SK": "Slovakia", "SI": "Slovenia",
    "EE": "Estonia", "LT": "Lithuania",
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


def default_keys():
    return [k for k, m in SOURCES.items() if getattr(m, "DEFAULT_ON", True)]


def describe():
    return [{"key": m.KEY, "name": m.NAME, "countries": m.COUNTRIES, "kind": getattr(m, "KIND", ""),
             "notes": getattr(m, "NOTES", ""), "link": getattr(m, "LINK", ""),
             "domain": urlsplit(getattr(m, "BASE", "")).netloc.removeprefix("www."),
             "default_on": getattr(m, "DEFAULT_ON", True)} for m in SOURCES.values()]
