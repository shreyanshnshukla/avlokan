"""Turn results into alerts a person can act on.

An alert compares a place with its own past, never with a number someone
made up: a season is judged only against the same season in *earlier* years.
Replaying that over the whole record shows what the system would have said at
the time, which is the honest way to see whether the rules are any good.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

SEASON_NAME = {"post_monsoon": "after the monsoon", "winter": "in winter",
               "pre_monsoon": "before the monsoon", "monsoon": "during the monsoon"}
SEASON_ORDER = ["winter", "pre_monsoon", "monsoon", "post_monsoon"]

MIN_SCENES = 3          # clear images needed before a season says anything
MIN_YEARS = 3           # earlier years needed before "unusual" means anything
LOW_WATER_RATIO = 0.75  # below this share of the usual open water...
VEG_SHARE = 0.40        # plants cover at least this much of the lake...
VEG_JUMP = 0.15         # ...and this much more than usual


def seasons_table(ts: pd.DataFrame) -> pd.DataFrame:
    """One row per season: median open water, plant cover, and image count.
    December belongs to the winter that follows it."""
    ok = ts[ts["usable"]].copy()
    ok["veg_share"] = (ok["vegetated_ha"] / ok["lake_extent_ha"]).where(ok["lake_extent_ha"] > 0)
    ok["season_year"] = ok["date"].dt.year + (ok["date"].dt.month == 12)
    t = ok.groupby(["season_year", "season"]).agg(
        open_ha=("open_water_ha", "median"), veg_share=("veg_share", "median"), veg_ha=("vegetated_ha", "median"),
        scenes=("date", "size"), first=("date", "min"), last=("date", "max")).reset_index()
    t["order"] = t["season"].map(SEASON_ORDER.index)
    return t.sort_values(["season_year", "order"]).drop(columns="order").reset_index(drop=True)


def season_label(year: int, season: str) -> str:
    return f"winter {year - 1}-{str(year)[2:]}" if season == "winter" else f"{SEASON_NAME[season]} {year}"


def lake_alerts(site: str, name: str, ts: pd.DataFrame, lat: float, lon: float) -> list[dict]:
    t = seasons_table(ts)
    if not len(t):
        return []
    newest = t["last"].max()
    out = []
    for season, g in t[t["scenes"] >= MIN_SCENES].groupby("season"):
        g = g.sort_values("season_year")
        for _, r in g.iterrows():
            past = g[g["season_year"] < r["season_year"]]
            if len(past) < MIN_YEARS:
                continue
            usual_open, usual_veg = past["open_ha"].median(), past["veg_share"].median()
            base = {
                "site": site, "place": name, "lat": lat, "lon": lon,
                "year": int(r["season_year"]), "season": season, "period": season_label(int(r["season_year"]), season),
                "first_date": str(r["first"].date()), "last_date": str(r["last"].date()),
                "images": int(r["scenes"]), "compared_years": [int(y) for y in past["season_year"]],
                "past": False if (newest - r["last"]).days <= 120 else True,
            }
            low = r["open_ha"] < LOW_WATER_RATIO * usual_open
            planty = r["veg_share"] >= VEG_SHARE and r["veg_share"] - usual_veg >= VEG_JUMP
            if not (low or planty):
                continue
            drop = float(1 - r["open_ha"] / usual_open)
            years = g[g["season_year"] <= r["season_year"]]
            out.append(base | {
                "id": f"{site}-{int(r['season_year'])}-{season}", "kind": "lake",
                "title": f"Open water down {drop:.0%}" if low else f"Plants cover {r['veg_share']:.0%} of the lake",
                "severity": round(max(drop, float(r["veg_share"] - usual_veg)), 3),
                "measures": [
                    {"name": "Open water", "unit": "ha", "value": round(float(r["open_ha"]), 1),
                     "usual": round(float(usual_open), 1), "triggered": bool(low),
                     "years": [[int(y), round(float(v), 1)] for y, v in zip(years["season_year"], years["open_ha"])]},
                    {"name": "Covered by plants", "unit": "%", "value": round(100 * float(r["veg_share"])),
                     "usual": round(100 * float(usual_veg)), "triggered": bool(planty),
                     "years": [[int(y), round(100 * float(v))] for y, v in zip(years["season_year"], years["veg_share"])]},
                ]})
    return out


def encroachment_alerts(site: str, name: str, folder: Path) -> list[dict]:
    path = folder / "encroachment" / "flags.csv"
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return []
    biggest = max(float(df["area_m2"].max()), 1.0) if len(df) else 1.0
    out = []
    for r in df.itertuples():
        conf = getattr(r, "confidence", None)
        out.append({
            # Keyed by place and year, not by row number, so a rerun that finds
            # one more flag can't hand someone's decision to a different spot.
            "id": f"{site}-build-{r.lat:.4f}-{r.lon:.4f}-{int(r.first_seen_year)}",
            "kind": "encroachment", "site": site, "place": name, "lat": float(r.lat), "lon": float(r.lon),
            "title": f"New construction, {r.area_m2:,.0f} m²", "zone": r.zone,
            "year": int(r.first_seen_year), "season": None, "period": f"first seen {int(r.first_seen_year)}",
            "first_date": None, "last_date": None, "severity": round(float(r.area_m2) / biggest, 3),
            "confidence": None if conf is None or pd.isna(conf) else float(conf),
            "past": False,
            "measures": [{"name": "Newly built area", "unit": "m²", "value": float(r.area_m2), "usual": None,
                          "triggered": True, "years": []}]})
    return out


def flood_alerts(site: str, name: str, folder: Path, lat: float, lon: float) -> list[dict]:
    path = folder / "flood" / "summary.json"
    if not path.exists():
        return []
    s = json.loads(path.read_text(encoding="utf-8"))
    ha = s.get("new_construction_in_high_risk_ha") or 0
    if ha <= 0:
        return []
    return [{"id": f"{site}-floodbuild-{s['years']}", "kind": "flood_exposure", "site": site, "place": name,
             "lat": lat, "lon": lon, "title": f"{ha:,.0f} ha built on high flood-risk ground",
             "year": int(str(s["years"])[-4:]), "season": None, "period": f"monsoons {s['years']}",
             "first_date": None, "last_date": None, "severity": 0.5, "past": False,
             "measures": [{"name": "New construction on high-risk ground", "unit": "ha", "value": ha, "usual": None,
                           "triggered": True, "years": []}]}]


def landslide_alerts(site: str, name: str, folder: Path) -> list[dict]:
    """Fresh candidates, and the known disaster the method was tested on.
    The test one is marked as past, so it can never be sent as news."""
    path = folder / "landslide" / "slides.csv"
    if not path.exists():
        return []
    df = pd.read_csv(path)
    summary = json.loads((folder / "landslide" / "summary.json").read_text(encoding="utf-8"))
    test = summary["runs"].get("test", {})
    p = folder / "landslide" / "ways.json"
    ways = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    out = []

    def value(r, name):
        v = getattr(r, name, 0.0)
        return 0.0 if v is None or pd.isna(v) else float(v)

    for r in df.itertuples():
        known = r.run == "test"
        if known and not (test.get("passed") and r.n == test.get("hit")):
            continue
        near, below, run = value(r, "built_near_ha"), value(r, "path_built_ha"), value(r, "run_m")
        size = float(r.area_ha) + value(r, "debris_ha")
        way = ways.get(f"{r.run}-{r.n}", [])
        seen = pd.Timestamp(r.after)
        out.append({
            "id": f"{site}-slide-{r.lat:.3f}-{r.lon:.3f}-{seen.year}" + ("-test" if known else ""),
            "kind": "landslide", "site": site, "place": name, "lat": float(r.lat), "lon": float(r.lon),
            "title": test["event"] if known else f"Possible landslide, {size:,.1f} ha",
            "evidence": r.evidence, "year": int(seen.year), "season": None,
            "period": "known disaster, used as a test" if known else f"new since {seen - pd.DateOffset(years=1):%B %Y}",
            "first_date": None, "last_date": None, "past": known, "source": test.get("source") if known else None,
            "pictures": [r.before, r.after_last], "length_m": float(r.length_m),
            "foot": [float(r.foot_lat), float(r.foot_lon)], "way": way,
            # Near homes first, then strong evidence, then size.
            "severity": round((2 if near > 0 else 1 if below > 0 else 0) + {"strong": 1, "fair": .5}.get(r.evidence, 0) + min(size, 50) / 100, 3),
            "measures": [{"name": n, "unit": u, "value": v, "usual": None, "triggered": True, "years": []} for n, u, v in (
                ("Ground that lost its plants", "ha", size), ("Height it fell", "m", float(r.fall_m)),
                ("Debris run along the stream", "m", run), ("Built-up land within 250 m", "ha", near),
                ("Built-up land along the stream, next 8 km", "ha", below)) if v or n.startswith("Built")]})
    return out
