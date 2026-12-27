"""The public lake page: fair comparisons, and an update that can't lose data."""

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update_lakes  # noqa: E402

from avlokan import lakes_page as lp  # noqa: E402

REPORT = {"aoi": "x", "name": "X Lake (Park)", "lake_boundary_ha": 100.0}


def table(values):
    d = pd.to_datetime([v[0] for v in values])
    return pd.DataFrame({"date": d, "open_water_ha": [v[1] for v in values], "usable": [v[2] if len(v) > 2 else True for v in values],
                         "season": ["post_monsoon" if m in (10, 11) else "winter" for m in d.month], "year": d.year})


def test_a_lake_is_compared_with_the_same_time_of_other_years():
    past = [(f"{y}-12-1{k}", 80) for y in range(2020, 2026) for k in range(3)] + [(f"{y}-05-10", 10) for y in range(2020, 2026)]
    r = lp.describe(table(past + [("2026-12-10", 21), ("2026-12-12", 20), ("2026-12-14", 90), ("2026-12-16", 5, False)]), REPORT)
    assert (r["usual_ha"], r["usual_years"], r["date"], r["name"]) == (80.0, 6, "2026-12-14", "X Lake")
    assert r["now_ha"] == 21.0 and r["share"] == pytest.approx(0.2625, abs=1e-3)       # one odd image does not decide it


def test_no_comparison_without_enough_years():
    r = lp.describe(table([("2024-12-10", 80), ("2025-12-10", 80), ("2026-12-10", 20)]), REPORT)
    assert r["usual_ha"] is None and r["share"] is None


def test_the_published_record_is_whole(tmp_path):
    for k in lp.ORDER:
        assert update_lakes.begin(k, tmp_path / k) == "repository"
    out = lp.write_index(tmp_path, ROOT / "web" / "lakes")
    assert [x["key"] for x in out["lakes"]] == list(lp.ORDER)
    for x in out["lakes"]:
        assert 0 < x["now_ha"] <= x["outline_ha"] and x["usual_years"] >= 8 and x["images"] > 200
        days = [p["date"] for p in x["pictures"]]
        assert days == sorted(days) and {d[:4] for d in days} == {str(y) for y in range(2017, 2027)}


def test_an_older_live_copy_never_replaces_a_newer_record(tmp_path):
    seed = lp.SEED / "sirpur"
    ts = pd.read_csv(seed / "water_timeseries.csv")

    def live(rows):
        return lambda path: rows.to_csv(index=False).encode() if path.endswith(".csv") else (seed / "report.json").read_bytes()

    assert update_lakes.begin("sirpur", tmp_path, live(ts.iloc[:-40])) == "repository"
    assert len(pd.read_csv(tmp_path / "water_timeseries.csv")) == len(ts)
    newer = pd.concat([ts, ts.iloc[[-1]].assign(date="2027-01-03", usable=True)])
    assert update_lakes.begin("sirpur", tmp_path, live(newer)) == "live site"
    assert json.loads((tmp_path / "report.json").read_text())["aoi"] == "sirpur"
    assert update_lakes.begin("sirpur", tmp_path, lambda p: 1 / 0) == "repository"
