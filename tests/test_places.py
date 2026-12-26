"""Finding lakes in the water record, and surveying several places in turn."""

import json
import sys
import time
from dataclasses import replace

import numpy as np
from fastapi.testclient import TestClient

from avlokan import places
from avlokan.config import DATA, LAKES
from avlokan.geo import Grid
from avlokan.landslide.places import HILLS
from avlokan.panel.jobs import Jobs
from avlokan.panel.server import create_app

GRID = Grid.for_aoi(LAKES["bilawali"], DATA.crs, DATA.resolution_m)


def put(a, r, c, h, w, v=True):
    a[r:r + h, c:c + w] = v


def test_a_bund_does_not_split_a_lake_but_neighbours_stay_apart():
    w = np.zeros(GRID.shape, bool)
    put(w, 50, 50, 40, 40)
    put(w, 50, 93, 40, 20)        # the other side of a 30 m bund
    put(w, 200, 200, 30, 30)      # a different lake
    put(w, 10, 10, 5, 5)          # a pond
    got = places.find_lakes(w, GRID)
    assert [d["ha"] for d in got] == [24.0, 9.0]
    assert places.lake_at(w, GRID, got[0]["lat"], got[0]["lon"]).sum() == 2400
    assert places.lake_at(w, GRID, got[1]["lat"], got[1]["lon"]).sum() == 900


def test_the_point_is_in_the_water_even_for_a_ring():
    w = np.zeros(GRID.shape, bool)
    put(w, 50, 50, 60, 60)
    put(w, 70, 70, 20, 20, False)
    d = places.find_lakes(w, GRID)[0]
    one = places.lake_at(w, GRID, d["lat"], d["lon"], join_m=0)
    assert one.sum() == w.sum()
    x, y = GRID.pixel_to_lonlat(80, 80)
    assert places.km(d["lat"], d["lon"], y, x) > 0.1


def test_published_position_finds_the_big_lake_nearby_not_the_far_one():
    aoi = replace(LAKES["bilawali"], lat=22.60, lon=75.80)
    lake = {"ha": 100, "lat": 22.61, "lon": 75.81, "box": [75.805, 22.605, 75.815, 22.615]}
    pond = {"ha": 9, "lat": 22.605, "lon": 75.803, "box": [75.803, 22.604, 75.804, 22.606]}
    far = {"ha": 2000, "lat": 22.70, "lon": 75.9, "box": [75.89, 22.69, 75.91, 22.71]}
    assert places.match(aoi, [far, pond, lake]) is lake
    assert places.match(aoi, [far]) is None


def fake_record(aoi, grid):
    """A lake 1.2 km east of where Bilawali is thought to be, one near each of the
    others, and one nobody has listed."""
    from pyproj import Transformer

    occ = np.zeros(grid.shape, "uint8")
    t = Transformer.from_crs("EPSG:4326", grid.crs, always_xy=True)
    spots = [(l.lat, l.lon + (.012 if k == "bilawali" else 0)) for k, l in LAKES.items()] + [(22.76, 75.80)]
    rr, cc = np.mgrid[:grid.shape[0], :grid.shape[1]]
    x, y = grid.pixel_to_xy(rr, cc)
    for lat, lon in spots:
        x0, y0 = t.transform(lon, lat)
        occ[(x - x0) ** 2 + (y - y0) ** 2 < 300 ** 2] = 80
    return occ


def test_locate_corrects_frames_lists_the_rest_and_keeps_names(tmp_path):
    f = tmp_path / "lakes.json"
    rows = places.locate(f, load=fake_record, log=lambda m: None)
    assert [r["key"] for r in rows][:4] == list(LAKES) and len(rows) == 5
    got = places.lakes(f)
    b = got["bilawali"]
    assert places.km(b.lat, b.lon, LAKES["bilawali"].lat, LAKES["bilawali"].lon + .012) < .05 and b.verified and b.seed
    assert got["sirpur"] == LAKES["sirpur"]          # already checked against real pictures: untouched
    data = json.loads(f.read_text())
    data["lakes"][4]["name"] = "Khajrana Talab"
    data["lakes"].append(data["lakes"][4] | {"key": "../../etc"})
    f.write_text(json.dumps(data))
    assert "../../etc" not in places.lakes(f)
    assert places.locate(f, load=fake_record, log=lambda m: None)[4]["name"] == "Khajrana Talab"


def client_with(tmp_path, code_for):
    jobs = Jobs([tmp_path], tmp_path / "logs",
                planner=lambda key, kind, roots: [("Working", [sys.executable, "-c", code_for(key)])])
    return TestClient(create_app([tmp_path], tmp_path / "d.db", tmp_path / "cache", jobs))


def until(c, done, seconds=20):
    for _ in range(seconds * 20):
        j = c.get("/api/survey").json()["job"]
        if done(j):
            return j
        time.sleep(.05)
    raise AssertionError(j)


def test_one_failure_does_not_cost_the_rest_of_the_queue(tmp_path):
    c = client_with(tmp_path, lambda k: "raise SystemExit('No space left')" if k == "bilawali" else "print('ok')")
    j = c.post("/api/survey", json={"site": "all"}).json()["job"]
    hills = ["mountains", *HILLS]
    assert [j["site"]] + [q["site"] for q in j["queue"]] == [*hills, "indore", *LAKES]
    r = until(c, lambda j: j["status"] != "running")["results"]
    assert {k: v["status"] for k, v in r.items()} == {"indore": "done", **{k: "done" for k in hills}, **{k: "done" for k in LAKES}, "bilawali": "failed"}
    assert "disk is full" in r["bilawali"]["why"]


def test_stop_ends_the_queue_and_continue_right_after_works(tmp_path):
    c = client_with(tmp_path, lambda k: "import time; time.sleep(30)" if k == "mountains" else "print('ok')")
    c.post("/api/survey", json={"site": "all"})
    time.sleep(.3)
    c.post("/api/survey/stop", json={})
    assert c.post("/api/survey", json={"site": "sirpur"}).json()["job"]["site"] == "sirpur"
    j = until(c, lambda j: j["status"] != "running")
    assert j["status"] == "done" and j["queue"] == [] and j["results"]["mountains"]["status"] == "stopped"


def test_found_lakes_are_offered_in_the_panel(tmp_path):
    places.locate(tmp_path / "lakes.json", load=fake_record, log=lambda m: None)
    c = client_with(tmp_path, lambda k: "print('ok')")
    extra = [s for s in c.get("/api/sites").json() if s["extra"]]
    assert len(extra) == 1 and not extra[0]["ready"]
    assert c.get(f"/api/sites/{extra[0]['key']}").json()["kind"] == "lake"
    assert c.post("/api/survey", json={"site": extra[0]["key"]}).status_code == 200


def test_a_winter_is_named_by_both_its_years():
    from avlokan.panel.briefing import lake_briefing
    from tests.test_panel import series

    ts = series({y: 60 for y in range(2017, 2027)}, months=(12, 12), per_season=3).assign(season="winter")
    b = lake_briefing("S", ts, 88)
    assert "in winter 2026-27" in b["headline"] and "2027" not in b["headline"]
