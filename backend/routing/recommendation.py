"""Route summaries and the safest-route ranking.

Ranking follows the assessment order:
  1. fewest Severe miles
  2. fewest High miles
  3. lowest average risk
  4. shortest travel time

"Severe miles" counts Severe and No Travel miles, and "High miles" counts High
and above, so a stretch that is No Travel can never look better than Severe.
Average risk is the mile-weighted mean of the 0 to 4 risk level.
"""
from .risk import HIGH, LEVEL_NAMES, MODERATE, NO_TRAVEL, SEVERE


def segment_miles(checkpoints, total_mi):
    """Miles each checkpoint stands for: halfway to its neighbours on each side."""
    n = len(checkpoints)
    out = []
    for i, cp in enumerate(checkpoints):
        lo = 0.0 if i == 0 else (checkpoints[i - 1]["mile"] + cp["mile"]) / 2
        hi = total_mi if i == n - 1 else (cp["mile"] + checkpoints[i + 1]["mile"]) / 2
        out.append(max(0.0, hi - lo))
    return out


def summarize(checkpoints):
    """Mile totals per risk tier. Each checkpoint needs `level` and `segment_mi`."""
    total = sum(c["segment_mi"] for c in checkpoints)
    by_level = [0.0] * 5
    for c in checkpoints:
        by_level[c["level"]] += c["segment_mi"]
    weighted = sum(c["level"] * c["segment_mi"] for c in checkpoints)
    return {
        "miles_by_level": {LEVEL_NAMES[i]: round(by_level[i], 1) for i in range(5)},
        "no_travel_miles": round(by_level[NO_TRAVEL], 1),
        "severe_miles": round(sum(by_level[SEVERE:]), 1),
        "high_miles": round(sum(by_level[HIGH:]), 1),
        "moderate_miles": round(sum(by_level[MODERATE:]), 1),
        "avg_risk": round(weighted / total, 2) if total else 0.0,
        "worst_level": max((c["level"] for c in checkpoints), default=0),
        "blocked": by_level[NO_TRAVEL] > 0,
    }


def sort_key(route):
    s = route["summary"]
    return (s["severe_miles"], s["high_miles"], s["avg_risk"], route["duration_h"])


CRITERIA = [
    ("severe_miles", "fewest Severe miles", "mi"),
    ("high_miles", "fewest High miles", "mi"),
    ("avg_risk", "lowest average risk", ""),
]


def rank(routes):
    """Sort best first and add `rank` plus a plain-language `reason` to the winner."""
    ordered = sorted(routes, key=sort_key)
    for i, r in enumerate(ordered):
        r["rank"] = i + 1
        r["recommended"] = i == 0
        r["reason"] = ""
    if len(ordered) == 1:
        ordered[0]["reason"] = "Only route available."
        return ordered

    best, other = ordered[0], ordered[1]
    reason = None
    for field, label, unit in CRITERIA:
        a, b = best["summary"][field], other["summary"][field]
        if a < b:
            reason = f"{label[0].upper()}{label[1:]}: {a} vs {b}{' ' + unit if unit else ''} on the next best route."
            break
    if reason is None:
        reason = "Weather risk is equal across routes, so it is the shortest travel time."
    if best["summary"]["blocked"]:
        reason += " Warning: every route has a No Travel stretch, this is the least bad option."
    best["reason"] = reason
    return ordered
