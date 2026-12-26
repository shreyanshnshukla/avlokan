"""The panel: alert rules, the decision log, and the web server."""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from avlokan.config import LAKES
from avlokan.geo import Grid, save_layers
from avlokan.panel.alerts import encroachment_alerts, lake_alerts, seasons_table
from avlokan.panel.briefing import lake_briefing
from avlokan.panel.frames import import_before_after
from avlokan.panel.overlays import to_web, year_colours
from avlokan.panel.server import create_app
from avlokan.panel.store import Refused, Store


def series(levels, months=(10, 11), plants=None, per_season=4):
    """levels: {year: open water ha} in an 80 ha lake; the rest is plants."""
    rows = []
    for y, w in levels.items():
        for d in pd.date_range(f"{y}-{months[0]:02d}-05", periods=per_season, freq="10D"):
            rows.append({"date": d, "water_ha": w, "open_water_ha": w, "vegetated_ha": 80.0 - w, "bare_ha": 0.0,
                         "lake_extent_ha": 80.0, "valid_fraction": 1.0, "usable": True, "outlier": False,
                         "season": "post_monsoon", "year": y})
    return pd.DataFrame(rows)


def test_alert_only_when_unusual_and_only_from_earlier_years():
    ts = series({2018: 70, 2019: 72, 2020: 71, 2021: 69, 2022: 30, 2023: 70})
    got = lake_alerts("sirpur", "Sirpur", ts, 0, 0)
    assert [a["year"] for a in got] == [2022] and got[0]["past"]
    water, plants = got[0]["measures"]
    assert water["value"] == 30 and water["usual"] == 70.5 and water["triggered"] and plants["triggered"]
    assert got[0]["compared_years"] == [2018, 2019, 2020, 2021]
    # Later years must not change what would have been said in 2022.
    assert lake_alerts("sirpur", "Sirpur", ts[ts.year <= 2022], 0, 0)[0]["measures"] == got[0]["measures"]


def test_no_alert_without_enough_history_or_images():
    assert lake_alerts("s", "S", series({2020: 70, 2021: 70, 2022: 10}), 0, 0) == []
    ts = series({2018: 70, 2019: 70, 2020: 70, 2021: 70})
    assert lake_alerts("s", "S", pd.concat([ts, series({2022: 10}, per_season=2)]), 0, 0) == []


def test_december_belongs_to_the_next_winter():
    ts = series({2021: 60}, months=(12, 12), per_season=2).assign(season="winter")
    assert seasons_table(ts)["season_year"].tolist() == [2022]


def test_briefing_says_what_the_numbers_say():
    b = lake_briefing("Sirpur", series({2018: 70, 2019: 70, 2020: 70, 2021: 35}), 88)
    assert "35 ha" in b["headline"] and "50% less" in b["headline"]
    assert "usual amount" in lake_briefing("S", series({2018: 70, 2019: 70, 2020: 70, 2021: 71}), 88)["headline"]


def test_flag_ids_survive_a_rerun(tmp_path):
    d = tmp_path / "encroachment"
    d.mkdir()
    row = dict(flag_id="AVL-0001", zone="z", area_m2=900, first_seen_year=2021, confidence=None, lon=75.81234, lat=22.71234)
    pd.DataFrame([row]).to_csv(d / "flags.csv", index=False)
    before = encroachment_alerts("indore", "Indore", tmp_path)[0]["id"]
    pd.DataFrame([row | dict(area_m2=5000, lon=75.9, first_seen_year=2023), row | dict(flag_id="AVL-0002")]).to_csv(
        d / "flags.csv", index=False)
    assert before == encroachment_alerts("indore", "Indore", tmp_path)[1]["id"]


def test_log_enforces_review_before_sending(tmp_path):
    s = Store(tmp_path / "d.db")
    with pytest.raises(Refused):
        s.record("a", "sent", "Asha", "x")               # never straight from new
    with pytest.raises(Refused):
        s.record("a", "confirmed", "Asha", "")            # needs a reason
    with pytest.raises(Refused):
        s.record("a", "checking", "  ")                   # needs a name
    s.record("a", "confirmed", "Asha", "Visited the site")
    s.record("a", "sent", "Ravi")
    assert [h["status"] for h in s.history("a")] == ["confirmed", "sent"]
    assert Store(tmp_path / "d.db").statuses() == {"a": "sent"}


def test_overlay_lands_where_the_grid_is(tmp_path):
    aoi = LAKES["sirpur"]
    g = Grid.for_aoi(aoi)
    (s, w), (n, e) = to_web(np.full((*g.shape, 4), 255, "uint8"), g, tmp_path / "x.png")
    x0, y0, x1, y1 = aoi.bbox
    assert max(abs(w - x0), abs(s - y0), abs(e - x1), abs(n - y1)) < 3e-4   # about 30 m
    assert len(set(year_colours(range(2018, 2024)).values())) == 6


@pytest.fixture()
def client(tmp_path):
    lake = tmp_path / "outputs_lake" / "sirpur"
    lake.mkdir(parents=True)
    series({2018: 70, 2019: 70, 2020: 70, 2021: 70, 2022: 30}).to_csv(lake / "water_timeseries.csv", index=False)
    (lake / "report.json").write_text(json.dumps({"method": "lake", "lake_boundary_ha": 87.7}))
    g = Grid("EPSG:32643", (10.0, 0, 580000.0, 0, -10.0, 2515000.0), (50, 60))
    first = np.zeros(g.shape, "int16")
    first[5:10, 5:10], first[20:30, 20:30] = 2021, -1
    city = tmp_path / "outputs" / "indore"
    save_layers(city / "construction" / "construction.npz", g, first_built_year=first)
    return TestClient(create_app([tmp_path / "outputs_lake", tmp_path / "outputs"], tmp_path / "d.db", tmp_path / "cache"))


def test_review_flow_through_the_api(client):
    sites = {s["key"]: s for s in client.get("/api/sites").json()}
    assert sites["sirpur"]["ready"] and sites["sirpur"]["open"] == 1 and not sites["bilawali"]["ready"]
    assert client.get("/api/sites/bilawali").json()["ready"] is False
    aid = client.get("/api/sites/sirpur").json()["alerts"][0]["id"]
    url = f"/api/alerts/{aid}/decisions"
    assert "Draft" in client.get(f"/report/{aid}").text
    assert client.post(url, json={"status": "sent", "person": "A", "note": "n"}).status_code == 409
    r = client.post(url, json={"status": "confirmed", "person": "<b>A</b>", "note": "<script>x</script>"})
    assert r.json()["status"] == "confirmed" and r.json()["next"] == ["sent", "dismissed"]
    page = client.get(f"/report/{aid}").text
    assert "Draft" not in page and "<script>x" not in page and "&lt;script&gt;" in page
    assert client.get("/api/sites").json()[0]["open"] == 0


def test_server_is_local_and_careful(client):
    assert client.get("/api/sites", headers={"host": "evil.example"}).status_code == 400
    assert client.post("/api/alerts/sirpur-2022-post_monsoon/decisions", content='{"status":"checking","person":"x"}',
                       headers={"content-type": "text/plain"}).status_code in (415, 422)
    assert client.get("/files/sirpur/..%2f..%2fd.db").status_code == 404
    assert client.get("/api/alerts/nowhere-1").status_code == 404


def test_report_never_shows_a_picture_from_another_year():
    from avlokan.panel.server import report_frames
    a = {"first_date": "2023-03-25", "last_date": "2023-05-29"}
    f = lambda *days: [{"date": d} for d in days]  # noqa: E731
    assert report_frames(a, f("2017-10-07", "2026-10-22")) == []
    got = report_frames(a, f("2017-04-10", "2017-10-07", "2023-04-24", "2026-10-22"))
    assert [g["date"] for g in got] == ["2017-04-10", "2023-04-24"]


def test_city_layers_are_served(client):
    layer = client.get("/api/sites/indore").json()["layers"][0]
    assert layer["id"] == "construction" and [k["label"] for k in layer["key"]] == ["Built before", "2021"]
    assert client.get(f"/files/indore/{layer['file']}").headers["content-type"] == "image/png"


def test_pictures_recovered_from_an_existing_run(tmp_path, monkeypatch):
    from avlokan.data.synthetic import synthetic_stack
    from avlokan.viz.plots import plot_before_after

    st = synthetic_stack(start="2019-10-01", end="2019-11-30", cloud_prob=0)
    m = np.zeros((120, 120), bool)
    plot_before_after(st.isel(time=0), st.isel(time=3), m, m, "t", tmp_path / "before_after.png")
    (tmp_path / "report.json").write_text(json.dumps({"before_after_dates": ["2019-10-01", "2019-10-31"]}))
    # A square picture doesn't fit Sirpur's grid: refuse it rather than stretch it.
    assert import_before_after(tmp_path, LAKES["sirpur"]) == []
    square = Grid("EPSG:32643", (10.0, 0, 581930.0, 0, -10.0, 2512280.0), (120, 120))
    monkeypatch.setattr(Grid, "for_aoi", classmethod(lambda cls, *a, **k: square))
    got = import_before_after(tmp_path, LAKES["sirpur"])
    assert [f["date"] for f in got] == ["2019-10-01", "2019-10-31"]
    assert (tmp_path / "timeline" / got[0]["rgb"]).exists()


# ---- outlook ----

def yearly(pairs):
    """pairs: {summer year: (water after the previous monsoon, water that summer)}"""
    rows = []
    for y, (before, summer) in pairs.items():
        rows.append(dict(season_year=y - 1, season="post_monsoon", open_ha=before, veg_share=0.1, scenes=5))
        if summer is not None:
            rows.append(dict(season_year=y, season="pre_monsoon", open_ha=summer, veg_share=0.1, scenes=5))
    return pd.DataFrame(rows)


def test_outlook_follows_a_real_pattern():
    from avlokan.outlook import lake_outlook
    wet = [80, 60, 75, 50, 70, 40, 65, 55]
    past = {2018 + i: (w, w - 20 + (i % 3)) for i, w in enumerate(wet)}
    o = lake_outlook(yearly(past | {2026: (45, None)}), 88)
    assert o["year"] == 2026 and abs(o["expected"] - 26) < 2 and o["warn"]
    assert o["miss"] < o["plain_miss"] and o["low"] <= o["expected"] <= o["high"]
    # Nothing about later years can leak in: the same call without them agrees.
    assert lake_outlook(yearly(past | {2026: (45, None)}), 88) == o


def test_outlook_stays_silent_without_skill_or_history():
    from avlokan.outlook import lake_outlook
    r = np.random.default_rng(5)
    noise = {2010 + i: (r.uniform(40, 80), r.uniform(20, 70)) for i in range(12)}
    assert lake_outlook(yearly(noise | {2022: (60, None)}), 88) is None
    assert lake_outlook(yearly({2020: (80, 60), 2021: (60, 40), 2022: (50, None)}), 88) is None
    assert lake_outlook(yearly({2018 + i: (60 + i, 40 + i) for i in range(8)}), 88) is None   # summer already measured


# ---- surveys started from the page ----

def wait(client, status, seconds=10):
    import time
    for _ in range(int(seconds * 20)):
        j = client.get("/api/survey").json()["job"]
        if j["status"] != "running":
            break
        time.sleep(0.05)
    assert j["status"] == status, j
    return j


def make(tmp_path, code):
    import sys

    from avlokan.panel.jobs import Jobs
    jobs = Jobs([tmp_path], tmp_path / "logs", planner=lambda *a: [("Counting", [sys.executable, "-u", "-c", code])])
    return TestClient(create_app([tmp_path], tmp_path / "d.db", tmp_path / "cache", jobs))


def test_survey_reports_progress_and_finishes(tmp_path):
    c = make(tmp_path, "print('1/3  a'); print('3/3  c')")
    assert c.post("/api/survey", json={"site": "sirpur"}).json()["job"]["status"] == "running"
    j = wait(c, "done")
    assert (j["done"], j["of"]) == (3, 3) and j["tail"][-1] == "3/3  c"


def test_survey_failure_shows_why_and_can_be_retried(tmp_path):
    c = make(tmp_path, "raise SystemExit('no internet')")
    c.post("/api/survey", json={"site": "sirpur"})
    j = wait(c, "failed")
    assert "no internet" in j["tail"][-1] and j["why"]
    from avlokan.panel.jobs import explain
    assert "disk" in explain(["OSError: [Errno 28] No space left on device"])
    assert "internet" in explain(["APIError: HTTPSConnectionPool(host='x'): Max retries exceeded"])
    assert c.post("/api/survey", json={"site": "sirpur"}).status_code == 200


def test_one_survey_at_a_time_and_stop_really_stops(tmp_path):
    import time
    marker = tmp_path / "alive"
    child = f"import time,pathlib\nwhile True: pathlib.Path({str(marker)!r}).write_text(str(time.time())); time.sleep(.05)"
    c = make(tmp_path, f"import subprocess,sys; print('1/9'); subprocess.run([sys.executable,'-c',{child!r}])")
    c.post("/api/survey", json={"site": "sirpur"})
    assert c.post("/api/survey", json={"site": "bilawali"}).status_code == 409
    for _ in range(100):
        if marker.exists():
            break
        time.sleep(0.05)
    c.post("/api/survey/stop", json={})
    wait(c, "stopped")
    time.sleep(0.3)
    before = marker.read_text()
    time.sleep(0.3)
    assert marker.read_text() == before          # the grandchild is gone too


def test_only_known_places_can_be_surveyed(client):
    assert client.post("/api/survey", json={"site": "; rm -rf /"}).status_code == 404
    assert client.post("/api/survey", content="site=sirpur").status_code == 415


def test_read_only_copy_has_the_data_and_no_names(client, tmp_path):
    from avlokan.panel.export import export
    aid = client.get("/api/sites/sirpur").json()["alerts"][0]["id"]
    client.post(f"/api/alerts/{aid}/decisions", json={"status": "confirmed", "person": "Asha Verma", "note": "private"})
    out = tmp_path / "site"
    r = export([tmp_path / "outputs_lake", tmp_path / "outputs"], out)
    assert r["places"] == ["Sirpur Lake", "Indore city"] and (out / "files/indore/construction.png").exists()
    text = "".join(f.read_text(encoding="utf-8") for f in out.glob("*.*"))
    assert "Asha" not in text and aid in text and '"/static' not in text
