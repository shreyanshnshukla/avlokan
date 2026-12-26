"""Where in the hills is the rain unusual, up to three days ahead?

A weather model reads mountain rain far too low: for the night of the 2024
Wayanad disaster it had about 110 mm in two days where gauges had over 570. So
a fixed "so many mm" rule stays quiet when it matters. Instead each place is
compared with its own past monsoons in the same model.

    Watch     rain over 24, 48 or 72 hours that 1 day in 10 reaches
    Warning   that 1 day in 50 reaches

Tried on seven deadly landslides from 2022 to 2025, using only other years to
set the levels, "Warning" was reached before 2 and "Watch" before 5. That makes
this a list of places to look at, not a prediction, so nothing here is offered
for sending to anyone. The official landslide forecast is the Geological Survey
of India's: https://bhusanket.gsi.gov.in
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .places import RAIN_POINTS

FORECAST = "https://api.open-meteo.com/v1/forecast"
HISTORY = "https://historical-forecast-api.open-meteo.com/v1/forecast"
SPANS = (24, 48, 72)
WATCH, WARNING = 0.90, 0.98
LEVELS = ["Normal", "Watch", "Warning"]
FIRST_YEAR = 2022
IST = timezone(timedelta(hours=5, minutes=30))
TESTED = {"disasters": 7, "warning": 2, "watch": 5}


def totals(mm) -> pd.DataFrame:
    s = pd.Series(np.nan_to_num(np.asarray(mm, float)))
    return pd.DataFrame({h: s.rolling(h, min_periods=1).sum() for h in SPANS})


def _get(url: str, params: dict, tries: int = 3):
    import time

    import requests

    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=60)
            r.raise_for_status()
            return r.json()
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def local_levels(point, years, get=_get) -> dict:
    """{span: [watch mm, warning mm]} from this place's own past monsoons."""
    days = []
    for y in years:
        a = get(HISTORY, {"latitude": point.lat, "longitude": point.lon, "hourly": "precipitation",
                          "start_date": f"{y}-05-15", "end_date": f"{y}-10-31", "timezone": "Asia/Kolkata"})
        t = totals(a["hourly"]["precipitation"])
        t.index = pd.to_datetime(a["hourly"]["time"])
        days.append(t.resample("D").max())
    d = pd.concat(days)
    return {str(h): [round(float(d[h].quantile(q)), 1) for q in (WATCH, WARNING)] for h in SPANS}


def learn(path: Path, get=_get, today: date | None = None, log=print) -> dict:
    """The levels for every place, worked out once a year and kept."""
    today = today or date.today()
    last = today.year if today >= date(today.year, 11, 5) else today.year - 1
    years = list(range(max(FIRST_YEAR, last - 4), last + 1))
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if known.get("years") != years:
        known = {"years": years, "levels": {}}
    path.parent.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(RAIN_POINTS, 1):
        if p.key not in known["levels"]:
            log(f"{i}/{len(RAIN_POINTS)}  past monsoons in {p.district}")
            known["levels"][p.key] = local_levels(p, years, get)
            path.write_text(json.dumps(known, indent=1), encoding="utf-8")
    return known


def fetch_forecast(points=RAIN_POINTS, get=_get) -> list[dict]:
    body = get(FORECAST, {"latitude": ",".join(str(p.lat) for p in points), "longitude": ",".join(str(p.lon) for p in points),
                          "hourly": "precipitation,snowfall", "past_days": 7, "forecast_days": 4, "timezone": "Asia/Kolkata"})
    return body if isinstance(body, list) else [body]


def assess(point, answer: dict, levels: dict, now: datetime) -> dict:
    """The most unusual rain from a day ago to three days ahead."""
    t = pd.to_datetime(answer["hourly"]["time"])
    # Rain only: winter snow in the high Himalaya loads no slope with water today.
    # Snowfall comes in cm of fresh snow; Open-Meteo counts 0.7 cm to 1 mm of water.
    fell, snow = (np.nan_to_num(np.asarray(answer["hourly"][k], float)) for k in ("precipitation", "snowfall"))
    mm = np.clip(fell - snow / 0.7, 0, None)
    tot = totals(mm)
    here = pd.Timestamp(now.astimezone(IST).replace(tzinfo=None))
    ahead = np.asarray((t > here - pd.Timedelta(hours=24)) & (t <= here + pd.Timedelta(hours=72)))
    best = {"share": -1.0}
    for h in SPANS:
        watch, warning = levels[str(h)]
        x = tot[h].to_numpy()[ahead]
        i = int(x.argmax())
        lv = int(x[i] >= max(watch, 10)) + int(x[i] >= max(warning, 20))   # a dry place's 1-in-10 day is no event
        share = float(x[i] / max(warning, 20))
        if (lv, share) > (best.get("level", 0), best["share"]):
            best = {"level": lv, "share": share, "hours": h, "mm": round(float(x[i]), 1), "watch_mm": watch,
                    "warning_mm": warning, "peak": pd.Timestamp(np.asarray(t)[ahead][i]).isoformat(timespec="minutes")}
    daily = pd.Series(mm, index=t).resample("D").sum()
    return {"key": point.key, "place": point.name, "district": point.district, "state": point.state, "lat": point.lat,
            "lon": point.lon, "level_name": LEVELS[best["level"]], **best, "share": round(best["share"], 2),
            "days": [[str(d.date()), round(float(v), 1)] for d, v in daily.items()]}


def update(folder: Path, get=_get, now: datetime | None = None, log=print) -> dict:
    now = now or datetime.now(timezone.utc)
    known = learn(folder / "rain_levels.json", get, now.astimezone(IST).date(), log)
    rows = [assess(p, a, known["levels"][p.key], now) for p, a in zip(RAIN_POINTS, fetch_forecast(get=get))]
    rows.sort(key=lambda r: (-r["level"], -r["share"]))
    body = {"at": now.isoformat(timespec="minutes"), "years": known["years"], "places": rows}
    tmp = folder / "rain.tmp"
    tmp.write_text(json.dumps(body, indent=1), encoding="utf-8")
    tmp.replace(folder / "rain.json")
    return body
