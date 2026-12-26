"""Landslides, rain in the hills, and what may be sent to whom."""

import email
import io
import json
import zipfile
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from avlokan.config import AOI
from avlokan.flood.risk import slope_deg
from avlokan.geo import Grid
from avlokan.landslide import detect, places, rain
from avlokan.panel.server import create_app

GRID = Grid.for_aoi(AOI("h", "H", 11.487, 76.148, 0.012))
H, W = GRID.shape
YY, XX = np.mgrid[:H, :W]


def land(ndvi=0.8):
    red = np.full((H, W), 0.04, "float32")
    nir = red * (1 + ndvi) / (1 - ndvi)
    return {"B02": red * .8, "B03": red * 1.5, "B04": red.copy(), "B08": nir, "B11": np.full((H, W), 0.15, "float32")}


def bare(b, m):
    for k, v in {"B02": .10, "B03": .13, "B04": .18, "B08": .22, "B11": .30}.items():
        b[k][m] = v


HILL = np.where(XX < 130, 900 - XX * 6.0, 120 - (XX - 130) * 0.05).astype("float32")   # 31 degree slope, then a valley floor


def look(after, before=None, dem=HILL, built=None):
    loss, drop, shift = detect.plant_loss(before or land(), after)
    return detect.find_slides(loss, drop, dem, slope_deg(dem, 10.0), GRID, built), shift


def test_finds_the_slide_and_leaves_fields_roads_and_seasons_alone():
    after = land(0.70)                                               # everything a little drier than last year
    slide = (np.abs(YY - 100) < 5) & (XX > 30) & (XX < 160)          # breaks away high up, runs out on the flat
    field = (YY > 180) & (YY < 220) & (XX > 170) & (XX < 210)        # harvested, flat
    contour_road = (np.abs(XX - 60) < 2) & (YY > 150)                # cut along the slope: long, hardly any fall
    for m in (slide, field, contour_road):
        bare(after, m)
    homes = (np.abs(YY - 100) < 12) & (np.abs(XX - 175) < 5)
    (found, labels), shift = look(after, built=homes)
    assert shift == pytest.approx(0.10, abs=0.01)
    assert len(found) == 1 and labels[100, 80] == 1 and labels[200, 190] == 0
    s = found[0]
    assert s["area_ha"] == pytest.approx(slide.sum() / 100, rel=.05) and s["evidence"] == "strong"
    assert s["fall_m"] > 550 and s["built_near_ha"] > 0
    top = GRID.pixel_to_lonlat(100, 31)
    assert abs(s["lon"] - top[0]) < 1e-3                             # the point given is where it broke away


def test_snow_water_and_an_unchanged_hill_are_not_slides():
    after = land()
    m = (np.abs(YY - 100) < 8) & (XX > 30) & (XX < 100)
    for k, v in {"B02": .8, "B03": .8, "B04": .8, "B08": .75, "B11": .08}.items():
        after[k][m] = v
    assert look(after)[0][0] == [] and look(land())[0][0] == []


def test_debris_is_followed_down_the_stream_to_the_homes():
    # A hillside draining into a gentle valley that runs north, as at Mundakkai.
    dem = (np.where(XX < 130, 900 - XX * 6.0, 100 + np.abs(XX - 150) * 1.0) + YY * 0.3).astype("float32")
    after = land()
    scar = (np.abs(YY - 200) < 6) & (XX > 60) & (XX < 100)
    run = (np.abs(XX - 150) < 4) & (YY > 40) & (YY < 190)            # 3% grade: too flat to be a slide
    elsewhere = (np.abs(XX - 200) < 4) & (YY > 40) & (YY < 190)      # bare ground off the stream
    for m in (scar, run, elsewhere):
        bare(after, m)
    homes = (np.abs(XX - 156) < 3) & (YY > 60) & (YY < 70)
    (alone, _), _ = look(after, dem=dem, built=homes)
    assert len(alone) == 1 and alone[0]["built_near_ha"] == 0
    loss, _, _ = detect.plant_loss(land(), after)
    got, labels = detect.follow(alone, look(after, dem=dem)[0][1], loss, dem, GRID, homes)
    assert len(got) == 1 and labels[100, 150] == 1 and labels[100, 200] == 0
    s = got[0]
    assert s["debris_ha"] == pytest.approx(run.sum() / 100, rel=.05) and 1300 < s["run_m"] < 2700
    assert s["path_built_ha"] > 0 and s["built_near_ha"] > 0 and s["foot_lat"] > s["lat"]


def test_new_snow_that_melts_again_is_not_a_slide():
    after = land()
    m = (np.abs(YY - 100) < 8) & (XX > 30) & (XX < 100)
    bare(after, m)                                                   # bare on average...
    assert len(look(after)[0][0]) == 1
    after["GREEN"] = detect.greenness(land())                        # ...but green in one of the images
    assert look(after)[0][0] == []


def test_steep_ground_counts_only_above_homes():
    homes = (np.abs(YY - 100) < 5) & (np.abs(XX - 60) < 3)
    m = detect.steep_above_homes(HILL, slope_deg(HILL, 10.0), homes, GRID)
    assert m[100, 40] and not m[100, 80] and not m[100, 150]


NOW = datetime(2026, 7, 10, 6, 0, tzinfo=timezone.utc)


def weather(url, params):
    """Usual monsoon everywhere; a three-day storm ahead in the first place."""
    if "historical" in url:
        t = pd.date_range(params["start_date"], pd.Timestamp(params["end_date"]) + pd.Timedelta("23h"), freq="h")
        day = (t.dayofyear % 50).to_numpy()
        return {"hourly": {"time": [x.isoformat() for x in t], "precipitation": list(np.where(day == 0, 4.0, np.where(day < 6, 1.5, 0.2)))}}
    t = pd.date_range("2026-07-03", periods=264, freq="h")
    out = []
    for i in range(len(params["latitude"].split(","))):
        mm = np.full(264, 0.2)
        if i == 0:
            mm[180:220] = 8.0
        out.append({"hourly": {"time": [x.isoformat() for x in t], "precipitation": list(mm + 10.0), "snowfall": [7.0] * 264}})
    return out


def test_rain_is_judged_against_the_places_own_past(tmp_path):
    asked = []
    r = rain.update(tmp_path, get=lambda u, p: (asked.append(u), weather(u, p))[1], now=NOW, log=lambda m: None)
    first = r["places"][0]
    assert first["key"] == "wayanad" and first["level"] == 2 and sum(p["level"] for p in r["places"]) == 2
    assert r["years"] == [2022, 2023, 2024, 2025]                    # this year's monsoon can't judge itself
    asked.clear()
    rain.update(tmp_path, get=lambda u, p: (asked.append(u), weather(u, p))[1], now=NOW, log=lambda m: None)
    assert len(asked) == 1                                           # the past is learnt once


@pytest.fixture()
def hills(tmp_path):
    d = tmp_path / "o" / "wayanad" / "landslide"
    (d / "pictures").mkdir(parents=True)
    from avlokan.geo import save_layers
    from avlokan.panel.frames import save_frame, write_index
    g = Grid.for_aoi(places.HILLS["wayanad"])
    pic, mark = np.full((*g.shape, 3), 90, "uint8"), np.zeros((*g.shape, 4), "uint8")
    mark[400:440, 400:420] = (200, 55, 45, 190)
    write_index(d / "pictures", [save_frame(d / "pictures", x, pic, g, mark) for x in ("2023-12-01", "2024-12-01", "2025-12-20", "2026-12-20")])
    lon, lat = g.pixel_to_lonlat(400, 410)
    row = dict(n=1, area_ha=3.2, fall_m=210, length_m=400, slope_deg=33, drop=.5, evidence="strong", lat=lat, lon=lon,
               foot_lat=lat - .003, foot_lon=lon, built_near_ha=.4, to_built_m=90,
               debris_ha=1.0, run_m=900, path_built_ha=2.0, first_built_m=300)
    pd.DataFrame([row | dict(run="latest", before="2025-12-20", after="2026-10-01", after_last="2026-12-20"),
                  row | dict(run="latest", n=2, lat=lat + .01, area_ha=9, built_near_ha=0, before="2025-12-20", after="2026-10-01", after_last="2026-12-20"),
                  row | dict(run="test", before="2023-12-01", after="2024-08-10", after_last="2024-12-01")]).to_csv(d / "slides.csv", index=False)
    save_layers(d / "slides.npz", g, latest_slides=(mark[..., 3] > 0).astype("int16"), steep_above_homes=np.zeros(g.shape, bool))
    (d / "ways.json").write_text(json.dumps({"latest-1": [[lat, lon], [lat - .003, lon]]}))
    (d / "summary.json").write_text(json.dumps({"place": "wayanad", "runs": {
        "test": {"event": "Wayanad landslide, 30 July 2024", "source": "x", "passed": True, "hit": 1, "found": 5, "nearest_km": .01},
        "latest": {"before": ["2025-10-01", "2025-12-20"], "after": ["2026-10-01", "2026-12-20"], "found": 2, "seen": .97}}}))
    return TestClient(create_app([tmp_path / "o"], tmp_path / "d.db", tmp_path / "c"))


def decide(c, i, status, note="Looked at both pictures; the scar crosses the road."):
    return c.post(f"/api/alerts/{i}/decisions", json={"status": status, "person": "Asha Verma", "note": note})


def test_nothing_leaves_unconfirmed_and_a_past_disaster_never_does(hills):
    s = hills.get("/api/sites/wayanad").json()
    near, far, old = s["alerts"]
    assert near["measures"][3]["value"] == .4 and far["measures"][0]["value"] == 10 and len(near["way"]) == 2     # homes come before size
    assert old["past"] and "2 possible new landslides" in s["briefing"]["headline"]
    assert hills.get(f"/pack/{near['id']}.eml").status_code == 409
    decide(hills, old["id"], "confirmed")
    r = hills.get(f"/pack/{old['id']}.eml")
    assert r.status_code == 409 and "mistaken" in r.json()["error"]
    assert "Not for sending" in hills.get(f"/report/{old['id']}").text


def test_a_confirmed_finding_becomes_a_letter_with_evidence(hills):
    i = hills.get("/api/sites/wayanad").json()["alerts"][0]["id"]
    a = decide(hills, i, "confirmed").json()
    assert a["send"]["ready"] and "Asha Verma" in a["send"]["body"] and "not an official warning" in a["send"]["body"]
    assert a["offices"][0]["phone"].startswith("1077") and all(o["source"].startswith("https://") for o in a["offices"])
    m = email.message_from_bytes(hills.get(f"/pack/{i}.eml?to=desk@example.org").content)
    assert m["To"] == "desk@example.org" and m["X-Unsent"] == "1"
    assert {p.get_filename() for p in m.walk()} >= {"report.html", "cap-draft.xml"}
    z = zipfile.ZipFile(io.BytesIO(hills.get(f"/pack/{i}.zip").content))
    page, cap = z.read("report.html").decode(), z.read("cap-draft.xml").decode()
    assert page.count("data:image/png;base64,") == 2 and "/static/" not in page
    from xml.dom.minidom import parseString
    tag = lambda n: parseString(cap).getElementsByTagName(n)[0].firstChild.data
    assert tag("status") == "Draft" and tag("scope") == "Restricted" and tag("certainty") == "Possible"
    assert hills.get(f"/pack/{i}.eml?to=a%0d%0aBcc:x@y.z").status_code == 404


def test_rain_page_and_every_event_lies_in_its_frame(hills, tmp_path):
    rain.update(tmp_path / "o" / "mountains", get=weather, now=NOW, log=lambda m: None)
    s = hills.get("/api/sites/mountains").json()
    assert "Wayanad" in s["briefing"]["headline"] and s["alerts"] == [] and len(s["rain"]["places"]) == 26
    for k, e in places.EVENTS.items():
        x0, y0, x1, y1 = places.HILLS[k].bbox
        assert x0 < e.lon < x1 and y0 < e.lat < y1


def test_rain_can_never_be_sent():
    from avlokan import dispatch

    with pytest.raises(dispatch.NotReady):
        dispatch.check({"kind": "rain", "past": False, "status": "confirmed"})
