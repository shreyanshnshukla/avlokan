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
