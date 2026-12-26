"""Sanjaya's briefing: the state of a place in plain sentences.

Every sentence is assembled from measured numbers, with no language model, so
it can't say something the data doesn't.
"""

from __future__ import annotations

import pandas as pd

from .alerts import MIN_SCENES, SEASON_NAME, season_label, seasons_table


def _year(r) -> str:
    """A winter spans two years, so one number would name the wrong one."""
    y = int(r["season_year"])
    return f"{y - 1}-{str(y)[2:]}" if r["season"] == "winter" else str(y)


def _in(r) -> str:
    label = season_label(int(r["season_year"]), r["season"])
    return f"in {label}" if r["season"] == "winter" else label


def lake_briefing(name: str, ts: pd.DataFrame, outline_ha: float | None) -> dict:
    t = seasons_table(ts)
    t = t[t["scenes"] >= MIN_SCENES]
    if not len(t):
        return {"headline": f"{name}: not enough clear images yet.", "lines": []}
    now = t.iloc[-1]
    same = t[(t["season"] == now["season"]) & (t["season_year"] < now["season_year"])]
    when = SEASON_NAME[now["season"]]
    lines = []
    head = f"{now['open_ha']:.0f} ha of open water {_in(now)}"
    if len(same) >= 3:
        usual = same["open_ha"].median()
        d = now["open_ha"] / usual - 1
        head += (", about the usual amount." if abs(d) < 0.1 else
                 f", {abs(d):.0%} {'more' if d > 0 else 'less'} than usual for the season.")
        worst = same.loc[same["open_ha"].idxmin()]
        lines.append(f"The lowest {'winter' if now['season'] == 'winter' else 'year ' + when} was {_year(worst)}: {worst['open_ha']:.0f} ha of open water, with plants "
                     f"over {worst['veg_share']:.0%} of the lake. Plants now cover {now['veg_share']:.0%}.")
    else:
        head += "."
    summer = t[t["season"] == "pre_monsoon"]
    if len(summer) >= 4:
        early, late = summer.iloc[:3], summer.iloc[-3:]
        lines.append(f"Before the monsoon, open water averaged {early['open_ha'].mean():.0f} ha from "
                     f"{int(early['season_year'].iloc[0])} to {int(early['season_year'].iloc[-1])} and "
                     f"{late['open_ha'].mean():.0f} ha from {int(late['season_year'].iloc[0])} to "
                     f"{int(late['season_year'].iloc[-1])}.")
    if outline_ha:
        lines.append(f"All figures are inside the {outline_ha:.0f} ha outline where satellites recorded water since 1984. "
                     "Marsh that has always been under plants lies outside it and isn't counted.")
    return {"headline": head[0].upper() + head[1:], "lines": lines}


def hills_briefing(summary: dict, slides) -> dict:
    """What was found in a hill area, and whether the method earned belief."""
    from .report import nice

    new, test = summary["runs"].get("latest"), summary["runs"].get("test")
    lines = []
    if new:
        n = new["found"]
        homes = int((slides[slides["run"] == "latest"]["built_near_ha"].fillna(0) > 0).sum()) if n else 0
        head = "No new landslides seen." if n == 0 else f"{n} possible new landslide{'s' if n > 1 else ''} to check."
        if n:
            where = (("It is" if homes else "It isn't") if n == 1 else f"{homes} of them are" if homes > 1 else
                     "One of them is" if homes else "None of them is")
            lines.append(f"{where} within 250 m of built-up land. "
                         "New roads, quarries and cleared plantations can look the same, so check each one before you act.")
        lines.append(f"Compares pictures up to {nice(new['before'][1])} with pictures up to {nice(new['after'][1])}. "
                     f"Cloud left {1 - new['seen']:.0%} of the area unseen.")
    else:
        head = "Too cloudy lately to look for new landslides."
    if test:
        if test["passed"]:
            hit = slides[(slides["run"] == "test") & (slides["n"] == test["hit"])].iloc[0]
            lines.append(f"Tested on a known disaster first: {test['event']}. Avlokan found it by itself, "
                         f"{hit['area_ha'] + hit.get('debris_ha', 0):,.0f} ha with debris followed for "
                         f"{max(hit.get('run_m', 0), hit['length_m']) / 1000:.1f} km. It marked {test['found'] - 1} other places that season.")
        else:
            lines.append(f"Tested on a known disaster first: {test['event']}. Avlokan missed it, so don't rely on this area yet.")
    return {"headline": head, "lines": lines}


def rain_briefing(rain: dict) -> dict:
    from ..landslide.rain import TESTED

    up = [p for p in rain["places"] if p["level"] == 2]
    watch = [p for p in rain["places"] if p["level"] == 1]
    total = len(rain["places"])
    head = (f"Unusually heavy rain in {', '.join(p['district'] for p in up)}." if up else
            f"{len(watch)} of {total} hill districts to watch." if watch else f"No unusual rain in {total} hill districts.")
    return {"headline": head, "lines": [
        "Covers yesterday to three days ahead, each place compared with its own past monsoons.",
        f"This is a list of places to look at, not a prediction. Tried on {TESTED['disasters']} deadly landslides, it reached "
        f"Warning before {TESTED['warning']} and Watch before {TESTED['watch']}."]}
