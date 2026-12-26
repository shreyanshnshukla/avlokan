"""The panel's web server. Runs on this computer only.

There are no logins yet, so it answers only to localhost. Putting it on the
internet needs accounts first.
"""

from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import dispatch
from ..config import AREAS, LAKES
from ..landslide.places import EVENTS, HILLS
from ..offices import offices
from ..outlook import lake_outlook
from ..places import km, lakes
from . import alerts as rules
from . import report as reports
from .briefing import hills_briefing, lake_briefing, rain_briefing
from .frames import import_before_after, read_index
from .jobs import Busy, Jobs
from .overlays import city_layers, hill_layers
from .store import NEEDS_NOTE, NEXT, Refused, Store

STATIC = Path(__file__).parent / "static"
MOUNTAINS = "mountains"
RAIN_EVERY_H = 3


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


def create_app(roots: list[Path], db: Path, cache: Path, jobs: Jobs | None = None, version: str = "", watch_rain: bool = False) -> FastAPI:
    jobs = jobs or Jobs(roots, cache.parent)

    @asynccontextmanager
    async def life(_):
        leaving = threading.Event()
        if watch_rain:
            threading.Thread(target=keep_rain_fresh, args=(leaving,), daemon=True).start()
        yield
        leaving.set()
        jobs.stop()  # closing the panel shouldn't leave a survey running unseen

    app = FastAPI(title="Avlokan", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    app.state.quit = lambda: None  # scripts/panel.py puts the real one here
    store = Store(db)
    roots = [Path(r) for r in roots]

    def known_lakes():
        return lakes(roots[-1] / "lakes.json")  # read each time: a survey can correct it while the panel is open

    def rain_now() -> dict | None:
        p = roots[-1] / MOUNTAINS / "rain.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def keep_rain_fresh(leaving):
        """While the panel runs, read the forecast again every few hours. Only
        once someone has asked for it the first time."""
        from ..landslide.rain import update

        while not leaving.wait(60):
            r = rain_now()
            if r and (datetime.now(timezone.utc) - datetime.fromisoformat(r["at"])).total_seconds() > RAIN_EVERY_H * 3600:
                try:
                    update(roots[-1] / MOUNTAINS, log=lambda m: None)
                except Exception:  # offline: keep the last forecast, its time is on the page
                    leaving.wait(900)

    def hill_folder(key):
        return next((r / key for r in roots if (r / key / "landslide" / "summary.json").exists()), None)

    def area_folder(key):
        return next((r / key for r in roots if any((r / key / s).exists() for s in ("construction", "flood", "encroachment"))),
                    None)

    def site_alerts(key: str) -> list[dict]:
        mine = known_lakes()
        if key in mine:
            aoi, d = mine[key], lake_folder(roots, key)
            found = rules.lake_alerts(key, aoi.name, read_series(d / "water_timeseries.csv"), aoi.lat, aoi.lon) if d else []
        elif key == MOUNTAINS:
            return []
        elif key in HILLS:
            d = hill_folder(key)
            found = rules.landslide_alerts(key, HILLS[key].name, d) if d else []
        else:
            aoi, d = AREAS[key], area_folder(key)
            found = (rules.encroachment_alerts(key, aoi.name, d) + rules.flood_alerts(key, aoi.name, d, aoi.lat, aoi.lon)
                     if d else [])
        status = store.statuses()
        for a in found:
            a["status"] = status.get(a["id"], "new")
        return sorted(found, key=lambda a: (a["past"], -a["year"] if a["kind"] == "lake" else 0, -a["severity"]))

    def known(key: str):
        if key not in known_lakes() and key not in AREAS and key not in HILLS and key != MOUNTAINS:
            raise HTTPException(404, "No such place.")

    def frames_for(key: str) -> list[dict]:
        if key in HILLS:
            d = hill_folder(key)
            return read_index(d / "landslide" / "pictures") if d else []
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
        for key, aoi in HILLS.items():
            ready = hill_folder(key) is not None
            found = site_alerts(key) if ready else []
            out.append({"key": key, "name": aoi.name, "kind": "hills", "ready": ready, "checked": True, "extra": False,
                        "open": sum(not a["past"] and a["status"] in ("new", "checking") for a in found)})
        rain = rain_now()
        out.append({"key": MOUNTAINS, "name": "Hill rain watch", "kind": MOUNTAINS, "ready": rain is not None, "checked": True,
                    "extra": False, "open": sum(p["level"] == 2 for p in rain["places"]) if rain else 0})
        return out

    @app.get("/api/sites/{key}")
    def site(key: str):
        known(key)
        if key == MOUNTAINS:
            rain = rain_now()
            return {"key": key, "name": "Hill rain watch", "kind": MOUNTAINS, "checked": True, "bounds": [[8, 72], [33.5, 95]],
                    "alerts": [], "frames": [], "layers": [], "series": [], "ready": rain is not None, "outlook": None,
                    "latest": None, "rain": rain, "briefing": rain_briefing(rain) if rain else None}
        if key in HILLS:
            x0, y0, x1, y1 = HILLS[key].bbox
            d = hill_folder(key)
            out = {"key": key, "name": HILLS[key].name, "kind": "hills", "checked": True, "bounds": [[y0, x0], [y1, x1]],
                   "alerts": site_alerts(key), "frames": frames_for(key), "layers": [], "series": [], "ready": d is not None,
                   "outlook": None, "latest": None, "briefing": None, "test": EVENTS[key].name if key in EVENTS else None}
            if d:
                s = json.loads((d / "landslide" / "summary.json").read_text(encoding="utf-8"))
                out["layers"] = hill_layers(d, cache / key)
                out["briefing"] = hills_briefing(s, pd.read_csv(d / "landslide" / "slides.csv"))
                out["latest"] = s["runs"].get("latest", {}).get("after", [None, None])[1]
            return out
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
                    "department": reports.DEPARTMENT[a["kind"]], "ask": reports.ASK[a["kind"]], "offices": offices(a["site"]), "send": letter(a)}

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
            wanted.sort(key=lambda p: p[1] != "city")
            # Rain takes a minute and the hills a few, so they go first.
            wanted = [(MOUNTAINS, MOUNTAINS, "Hill rain watch")] + [(k, "hills", v.name) for k, v in HILLS.items()] + wanted
        else:
            known(s.site)
            wanted = [(MOUNTAINS, MOUNTAINS, "Hill rain watch")] if s.site == MOUNTAINS else [
                (s.site, "hills", HILLS[s.site].name)] if s.site in HILLS else [(s.site, "city", AREAS[s.site].name) if s.site in AREAS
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

    def report_page(a: dict) -> str:
        if a["kind"] == "landslide":
            folder, wanted = hill_folder(a["site"]) / "landslide" / "pictures", a["pictures"]
            by = {f["date"]: f for f in frames_for(a["site"])}
            mid = [(a["lat"] + a["foot"][0]) / 2, (a["lon"] + a["foot"][1]) / 2]
            frames = [{"date": d, "src": dispatch.close_up(folder, by[d], *mid, km(a["lat"], a["lon"], *a["foot"]) * 600 + 350, marks=i == 1)}
                      for i, d in enumerate(wanted) if d in by]
        else:
            frames = report_frames(a, frames_for(a["site"]))
        return reports.render(a, a["status"], store.history(a["id"]), frames, f"/files/{a['site']}/")

    def letter(a: dict) -> dict:
        """The message, ready to look over, or why it can't be sent."""
        try:
            dispatch.check(a)
        except dispatch.NotReady as e:
            return {"ready": False, "why": str(e)}
        subject, body = dispatch.message(a, store.history(a["id"]), reports)
        return {"ready": True, "subject": subject, "body": body}

    @app.get("/report/{alert_id}")
    def report(alert_id: str):
        return HTMLResponse(report_page(find(alert_id)))

    @app.get("/pack/{alert_id}.{kind}")
    def pack(alert_id: str, kind: str, to: str = ""):
        a = find(alert_id)
        try:
            dispatch.check(a)
        except dispatch.NotReady as e:
            raise HTTPException(409, str(e)) from None
        if kind not in ("zip", "eml") or len(to) > 200 or any(c in to for c in "\r\n"):
            raise HTTPException(404)
        page = dispatch.one_file(report_page(a), (STATIC / "report.css").read_text(encoding="utf-8"))
        h = store.history(alert_id)
        body = (dispatch.evidence(a, h, reports, page) if kind == "zip" else dispatch.email_file(a, h, reports, page, to))
        return Response(body, media_type="application/zip" if kind == "zip" else "message/rfc822",
                        headers={"Content-Disposition": f'attachment; filename="{alert_id}.{kind}"'})

    @app.get("/files/{key}/{name}")
    def file(key: str, name: str):
        known(key)
        if "/" in name or "\\" in name or not name.endswith(".png"):
            raise HTTPException(404)
        d = lake_folder(roots, key) if key in known_lakes() else None
        if key in HILLS and hill_folder(key):
            d = hill_folder(key) / "landslide" / "pictures"
            if (d / name).is_file():
                return FileResponse(d / name, headers={"Cache-Control": "no-cache"})
            d = None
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
