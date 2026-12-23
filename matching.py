"""Use consistent, directly advertised specifications for likely duplicate listings."""
from collections import defaultdict


def complete_matches(rows):
    groups = defaultdict(list)
    for row in rows:
        key = tuple(row.get(k) for k in ("country", "year", "mileage", "currency", "price"))
        if row.get("active") and not row.get("auction") and all(key) and key[2] >= 100 and row.get("source"):
            groups[key].append(row)
    for group in groups.values():
        if len(group) < 2 or len({r["source"] for r in group}) != len(group):
            continue
        # A series estimated from the year is no evidence.
        series = {r["series"] for r in group if r.get("series") and not r.get("series_estimated")}
        if len(series) > 1 or len({r["drive"] for r in group if r.get("drive")}) > 1:
            continue
        paints = {r["color"] for r in group if r.get("color") and not r.get("color_estimated")}
        ratings = {r["bhp"] for r in group if r.get("bhp") and not r.get("bhp_estimated")}
        if len(paints) > 1 or (ratings and max(ratings) - min(ratings) > 2):
            continue
        # A match remains an inference. Never write these values to the database
        # or reuse a photo guess or factory estimate as evidence for another ad.
        for row in group:
            if paints and (row.get("color_estimated") or (not row.get("color") and not row.get("color_rank"))):
                row.update(color=next(iter(paints)), color_estimated=True)
            if len(ratings) == 1 and not row.get("bhp") and not row.get("skip_estimate"):
                row.update(bhp=next(iter(ratings)), bhp_estimated=True)
    for row in rows:
        row.pop("skip_estimate", None)
        row.pop("color_rank", None)
