"""The panel's web server. Runs on this computer only.

There are no logins yet, so it answers only to localhost. Putting it on the
internet needs accounts first.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..config import AREAS, LAKES
from ..outlook import lake_outlook
from ..places import lakes
from . import alerts as rules
from . import report as reports
from .briefing import lake_briefing
from .frames import import_before_after, read_index
from .jobs import Busy, Jobs
from .overlays import city_layers
from .store import NEEDS_NOTE, NEXT, Refused, Store

STATIC = Path(__file__).parent / "static"


class Decision(BaseModel):
    status: str
    person: str
    note: str = ""


class Survey(BaseModel):
    site: str


def read_series(path: Path) -> pd.DataFrame:
    ts = pd.read_csv(path, parse_dates=["date"])
    for c in ("usable", "outlier"):
        if ts[c].dtype != bool:
            ts[c] = ts[c].astype(str).str.lower().eq("true")
    return ts


def lake_folder(roots: list[Path], key: str) -> Path | None:
    """Where this lake's best run is: the 'lake' method first, then the newest."""
    found = []
    for r in roots:
        d = r / key
        if (d / "water_timeseries.csv").exists() and (d / "report.json").exists():
            rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
            found.append((rep.get("method") == "lake", (d / "water_timeseries.csv").stat().st_mtime, d))
    return max(found)[2] if found else None


def report_frames(a: dict, frames: list[dict]) -> list[dict]:
    """The picture from the event itself, next to the earliest one from the
    same time of year. No picture beats one from the wrong year."""
    if not a["last_date"]:
        return []
    start, end = pd.Timestamp(a["first_date"]), pd.Timestamp(a["last_date"])
    margin = pd.Timedelta(days=10)
    during = [f for f in frames if start - margin <= pd.Timestamp(f["date"]) <= end + margin]
    if not during:
        return []
    now = during[len(during) // 2]
    doy = pd.Timestamp(now["date"]).day_of_year
    before = [f for f in frames if f["date"] < now["date"] and abs(pd.Timestamp(f["date"]).day_of_year - doy) <= 45]
    return before[:1] + [now]


def create_app(roots: list[Path], db: Path, cache: Path, jobs: Jobs | None = None, version: str = "") -> FastAPI:
    jobs = jobs or Jobs(roots, cache.parent)

    @asynccontextmanager
    async def life(_):
        yield
        jobs.stop()  # closing the panel shouldn't leave a survey running unseen

    app = FastAPI(title="Avlokan", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.state.quit = lambda: None  # scripts/panel.py puts the real one here
    store = Store(db)
    roots = [Path(r) for r in roots]

    def known_lakes():
        return lakes(roots[-1] / "lakes.json")  # read each time: a survey can correct it while the panel is open

    def area_folder(key):
        return next((r / key for r in roots if any((r / key / s).exists() for s in ("construction", "flood", "encroachment"))),
                    None)

    def site_alerts(key: str) -> list[dict]:
        mine = known_lakes()
        if key in mine:
            aoi, d = mine[key], lake_folder(roots, key)
            found = rules.lake_alerts(key, aoi.name, read_series(d / "water_timeseries.csv"), aoi.lat, aoi.lon) if d else []
        else:
            aoi, d = AREAS[key], area_folder(key)
            found = (rules.encroachment_alerts(key, aoi.name, d) + rules.flood_alerts(key, aoi.name, d, aoi.lat, aoi.lon)
                     if d else [])
        status = store.statuses()
        for a in found:
            a["status"] = status.get(a["id"], "new")
        return sorted(found, key=lambda a: (a["past"], -a["year"], -a["severity"]))

    def known(key: str):
        if key not in known_lakes() and key not in AREAS:
            raise HTTPException(404, "No such place.")

    def frames_for(key: str) -> list[dict]:
        mine = known_lakes()
        d = lake_folder(roots, key) if key in mine else None
        if d is None:
            return []
        return read_index(d / "timeline") or import_before_after(d, mine[key])

    def find(alert_id: str) -> dict:
        key = alert_id.split("-")[0]
        known(key)
        a = next((a for a in site_alerts(key) if a["id"] == alert_id), None)
        if a is None:
            raise HTTPException(404, "No such alert in the current results.")
        return a

    @app.get("/api/sites")
    def sites():
        out = []
        for group, kind in ((known_lakes(), "lake"), (AREAS, "city")):
            for key, aoi in group.items():
                ready = (lake_folder(roots, key) if kind == "lake" else area_folder(key)) is not None
                found = site_alerts(key) if ready else []
                out.append({"key": key, "name": aoi.name, "kind": kind, "ready": ready, "checked": aoi.verified,
                            "extra": key not in LAKES and key not in AREAS,
                            "open": sum(not a["past"] and a["status"] in ("new", "checking") for a in found)})
        return out

    @app.get("/api/sites/{key}")
    def site(key: str):
        known(key)
        is_lake = key not in AREAS
        aoi = known_lakes()[key] if is_lake else AREAS[key]
        x0, y0, x1, y1 = aoi.bbox
        out = {"key": key, "name": aoi.name, "kind": "lake" if is_lake else "city", "checked": aoi.verified,
               "bounds": [[y0, x0], [y1, x1]], "alerts": site_alerts(key), "frames": [], "layers": [], "series": [],
               "briefing": None, "ready": True, "outlook": None, "latest": None}
        if is_lake:
            d = lake_folder(roots, key)
            if d is None:
                out["ready"] = False
                return out
            ts = read_series(d / "water_timeseries.csv")
            rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
            ok = ts[ts["usable"]]
            out["outline_ha"] = rep.get("lake_boundary_ha")
            out["series"] = [[str(r.date.date()), round(r.open_water_ha, 1), round(r.vegetated_ha, 1), round(r.bare_ha, 1)]
                             for r in ok.itertuples()]
            out["images"] = {"total": len(ts), "used": len(ok)}
            out["briefing"] = lake_briefing(aoi.name, ts, rep.get("lake_boundary_ha"))
            out["frames"] = frames_for(key)
            out["outlook"] = lake_outlook(rules.seasons_table(ts), rep.get("lake_boundary_ha"))
            out["latest"] = str(ts["date"].max().date()) if len(ts) else None
        else:
            d = area_folder(key)
            if d is None:
                out["ready"] = False
                return out
            out["layers"] = city_layers(d, cache / key)
            s = d / "construction" / "summary.json"
            if s.exists():
                c = json.loads(s.read_text(encoding="utf-8"))
                ys = c["years"]
                out["briefing"] = {"headline": f"{c['new_construction_ha_total']:,.0f} ha newly built, {ys[0] + 1}-{ys[-1]}.",
                                   "lines": [f"Built-up land went from {c['built_up_ha_first_year']:,.0f} ha to "
                                             f"{c['built_up_ha_last_year']:,.0f} ha. {ys[-1]} is provisional: a new building "
                                             "counts fully only once it is still there the year after."]}
        return out

    @app.get("/api/alerts/{alert_id}")
    def alert(alert_id: str):
        a = find(alert_id)
        return a | {"history": store.history(alert_id), "next": NEXT[a["status"]], "needs_note": sorted(NEEDS_NOTE),
                    "finding": reports.finding(a), "basis": reports.basis(a), "limits": reports.LIMITS[a["kind"]],
                    "department": reports.DEPARTMENT[a["kind"]], "ask": reports.ASK[a["kind"]]}

    def json_only(request: Request):
        # A page on another site can post forms here but can't send JSON
        # without the browser asking first, so this keeps strangers out.
        if not request.headers.get("content-type", "").startswith("application/json"):
            raise HTTPException(415, "Send JSON.")

    @app.get("/api/about")
    def about():
        job = jobs.state()
        return {"version": version, "surveying": bool(job and job["status"] == "running")}

    @app.post("/api/quit", dependencies=[Depends(json_only)])
    def leave():
        jobs.stop()
        app.state.quit()
        return {"closed": True}

    @app.get("/api/survey")
    def survey_state():
        return {"job": jobs.state()}

    @app.post("/api/survey", dependencies=[Depends(json_only)])
    def survey_start(s: Survey):
        if s.site == "all":  # our own places; the others in the city are picked one by one
            wanted = [(k, "lake", v.name) for k, v in LAKES.items()] + [(k, "city", v.name) for k, v in AREAS.items()]
            wanted.sort(key=lambda p: p[1] != "city")  # the city is the quickest to show something new
        else:
            known(s.site)
            wanted = [(s.site, "city", AREAS[s.site].name) if s.site in AREAS
                      else (s.site, "lake", known_lakes()[s.site].name)]
        try:
            return {"job": jobs.start(*wanted)}
        except Busy as e:
            raise HTTPException(409, str(e)) from None

    @app.post("/api/survey/stop", dependencies=[Depends(json_only)])
    def survey_stop():
        return {"job": jobs.stop()}

    @app.post("/api/alerts/{alert_id}/decisions", dependencies=[Depends(json_only)])
    def decide(alert_id: str, d: Decision):
        find(alert_id)
        try:
            store.record(alert_id, d.status, d.person, d.note)
        except Refused as e:
            raise HTTPException(409, str(e)) from None
        return alert(alert_id)

    @app.get("/report/{alert_id}")
    def report(alert_id: str):
        a = find(alert_id)
        frames = report_frames(a, frames_for(a["site"]))
        return HTMLResponse(reports.render(a, a["status"], store.history(alert_id), frames, f"/files/{a['site']}/"))

    @app.get("/files/{key}/{name}")
    def file(key: str, name: str):
        known(key)
        if "/" in name or "\\" in name or not name.endswith(".png"):
            raise HTTPException(404)
        d = lake_folder(roots, key) if key in known_lakes() else None
        for folder in ([d / "timeline"] if d else []) + [cache / key]:
            if (folder / name).is_file():
                return FileResponse(folder / name, headers={"Cache-Control": "no-cache"})
        raise HTTPException(404)

    @app.exception_handler(HTTPException)
    def problem(_, e: HTTPException):
        return JSONResponse({"error": e.detail}, status_code=e.status_code)

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
