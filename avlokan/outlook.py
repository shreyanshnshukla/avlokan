"""Early warning: how much open water is a lake likely to have next summer?

A straight line from the season just gone to the summer after it, fitted on
that lake's own past. With one point per year there is no room for anything
cleverer, and it has to earn its place: each past summer is predicted from the
other years, and if that isn't clearly better than guessing "the usual", no
outlook is given at all.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_PAIRS = 6
MUST_BEAT = 0.85  # average miss must be under this share of the plain guess's

BEFORE = {"post_monsoon": "after the monsoon", "winter": "in winter"}


def _loo(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Misses when each year is left out: (this method, guessing the median)."""
    line, plain = [], []
    for i in range(len(y)):
        k = np.arange(len(y)) != i
        line.append(abs(y[i] - np.polyval(np.polyfit(x[k], y[k], 1), x[i])))
        plain.append(abs(y[i] - np.median(y[k])))
    return np.array(line), np.array(plain)


def lake_outlook(seasons: pd.DataFrame, outline_ha: float | None = None) -> dict | None:
    """seasons: panel.alerts.seasons_table. None when there is nothing honest
    to say: wrong time of year, too little history, or no skill."""
    t = seasons[seasons["scenes"] >= 2]
    if not len(t):
        return None
    now = t.iloc[-1]
    if now["season"] not in BEFORE:
        return None
    if now["season"] == "winter" and now["scenes"] < 3 and len(t) > 1 and t.iloc[-2]["season"] == "post_monsoon":
        now = t.iloc[-2]  # winter has barely started
    lead = 1 if now["season"] == "post_monsoon" else 0
    target = int(now["season_year"]) + lead
    by = t.pivot(index="season_year", columns="season", values="open_ha")
    if "pre_monsoon" not in by or pd.notna(by["pre_monsoon"].get(target, np.nan)):
        return None
    pairs = [(int(y), float(by[now["season"]].get(y - lead, np.nan)), float(v)) for y, v in by["pre_monsoon"].items()]
    pairs = [p for p in pairs if np.isfinite(p[1]) and np.isfinite(p[2])]
    if len(pairs) < MIN_PAIRS:
        return None
    x, y = np.array([p[1] for p in pairs]), np.array([p[2] for p in pairs])
    if np.ptp(x) < 1:
        return None
    miss, plain = _loo(x, y)
    if miss.mean() > MUST_BEAT * plain.mean():
        return None
    top = outline_ha or float("inf")
    guess = float(np.clip(np.polyval(np.polyfit(x, y, 1), now["open_ha"]), 0, top))
    spread = float(miss.max())  # with this few years, anything tighter has proved too confident
    summers = by["pre_monsoon"].dropna()
    usual = float(summers.median())
    return {"year": target, "expected": round(guess, 1), "low": round(max(0.0, guess - spread), 1),
            "high": round(min(top, guess + spread), 1), "usual": round(usual, 1), "from": BEFORE[now["season"]],
            "from_ha": round(float(now["open_ha"]), 1), "miss": round(float(miss.mean()), 1),
            "plain_miss": round(float(plain.mean()), 1), "tested_on": len(pairs), "worst_miss": round(spread, 1),
            "warn": bool(guess < 0.75 * usual),
            "years": [[int(k), round(float(v), 1)] for k, v in summers.items()]}
