"""The city scripts end to end, reading real GeoTIFFs through the real loader.

Only the catalogue search is replaced: it returns STAC items that point at
small files written here. Everything after that is the production path.
"""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pystac
import pytest
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import box, mapping

from avlokan import config
from avlokan.config import AOI
from avlokan.geo import Grid, load_layers

ROOT = Path(__file__).resolve().parents[1]
AREA = AOI(key="testville", name="Testville", lat=22.70, lon=75.80, pad_deg=0.01)
GRID = Grid.for_aoi(AREA)
PAD = 20                       # files extend past the area, as real tiles do
H, W = GRID.shape[0] + 2 * PAD, GRID.shape[1] + 2 * PAD
RNG = np.random.default_rng(3)


def _place(arr, r, c, h, w, value):
    arr[PAD + r:PAD + r + h, PAD + c:PAD + c + w] = value


class FakeCatalog:
    def __init__(self, items):
        self.items_by_collection = items

    def search(self, collections, bbox, datetime=None, query=None):
        out = []
        for it in self.items_by_collection.get(collections[0], []):
            if datetime:
                lo, hi = (pd.Timestamp(x, tz="UTC") for x in str(datetime).split("/"))
                start = pd.Timestamp(it.properties.get("start_datetime") or it.datetime)
                end = pd.Timestamp(it.properties.get("end_datetime") or it.datetime)
                if start > hi or end < lo:
                    continue
            if query and it.properties["eo:cloud_cover"] >= query["eo:cloud_cover"]["lt"]:
                continue
            out.append(it)

        class R:
            def items(self):
                return iter(out)
        return R()


@pytest.fixture()
def world(tmp_path, monkeypatch):
    a, b, c, d, e, f = GRID.transform
    transform = Affine(a, b, c - PAD * a, d, e, f - PAD * e)
    x0, y1 = transform.c, transform.f
    to_ll = Transformer.from_crs(GRID.crs, "EPSG:4326", always_xy=True).transform
    lon0, lat0 = to_ll(x0, y1 + H * e)
    lon1, lat1 = to_ll(x0 + W * a, y1)
    footprint = box(lon0, lat0, lon1, lat1)

    def item(name, when, assets, props=None, span=None):
        it = pystac.Item(id=name, geometry=mapping(footprint), bbox=list(footprint.bounds),
                         datetime=None if span else when, properties=props or {},
                         start_datetime=span[0] if span else None, end_datetime=span[1] if span else None)
        for key, arr in assets.items():
            path = tmp_path / f"{name}_{key}.tif"
            with rasterio.open(path, "w", driver="GTiff", height=H, width=W, count=1, dtype=arr.dtype,
                               crs=GRID.crs, transform=transform) as dst:
                dst.write(arr, 1)
            it.add_asset(key, pystac.Asset(href=str(path), media_type="image/tiff; application=geotiff",
                                           roles=["data"]))
        return it

    utc = timezone.utc
    items = {"io-lulc-annual-v02": [], "jrc-gsw": [], "sentinel-1-rtc": [], "cop-dem-glo-30": [], "sentinel-2-l2a": []}
    for y in range(2017, 2024):
        cls = np.full((H, W), 5, "uint8")
        _place(cls, 10, 10, 40, 40, 7)                      # old town
        _place(cls, 100, 100, 30, 30, 1)                    # lake
        if y >= 2020:
            _place(cls, 100, 130, 10, 10, 7)                # new, touching the lake
            _place(cls, 180, 20, 10, 10, 7)                 # new, nowhere near water
        if y == 2019:
            _place(cls, 60, 60, 10, 10, 7)                  # one-year flicker
        items["io-lulc-annual-v02"].append(
            item(f"lulc{y}", None, {"data": cls}, span=(datetime(y, 1, 1, tzinfo=utc), datetime(y + 1, 1, 1, tzinfo=utc))))

    occ = np.zeros((H, W), "uint8")
    _place(occ, 100, 100, 30, 30, 90)
    items["jrc-gsw"].append(item("jrc", datetime(2020, 1, 1, tzinfo=utc), {"occurrence": occ}))

    yy, _ = np.mgrid[:H, :W]
    items["cop-dem-glo-30"].append(item("dem", datetime(2020, 1, 1, tzinfo=utc), {"data": (560 - yy * 0.1).astype("float32")}))

    for day in (5, 17, 29):
        vv = RNG.normal(0.15, 0.02, (H, W)).astype("float32").clip(0.05)
        _place(vv, 100, 100, 30, 30, 0.004)                 # lake
        if day == 17:
            _place(vv, 150, 100, 30, 30, 0.004)             # flooded once
        items["sentinel-1-rtc"].append(item(f"s1_{day}", datetime(2025, 7, day, 0, 40, tzinfo=utc), {"vv": vv}))

    refl = {"B02": 800, "B03": 1000, "B04": 1200, "B08": 2500, "B11": 2300, "B12": 2000}
    for day, cloud in ((3, 1.0), (8, 2.0), (13, 3.0), (18, 35.0)):
        scl = np.full((H, W), 5, "uint8")
        if day == 13:
            _place(scl, 0, 0, 80, 80, 9)
        bands = {k: np.full((H, W), v + 1000 + (3000 if day == 13 else 0) * (k == "B02"), "uint16") for k, v in refl.items()}
        items["sentinel-2-l2a"].append(item(f"s2_{day}", datetime(2025, 2, day, 5, 20, tzinfo=utc), bands | {"SCL": scl},
                                            {"eo:cloud_cover": cloud, "s2:processing_baseline": "05.11"}))

    monkeypatch.setattr("avlokan.data.stac.open_catalog", lambda: FakeCatalog(items))
    monkeypatch.setitem(config.AREAS, "testville", AREA)
    monkeypatch.chdir(tmp_path)
    items["make"] = item
    return items


def run(script, *args):
    spec = importlib.util.spec_from_file_location(script, ROOT / "scripts" / f"{script}.py")
    mod = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = [script, *args]
    try:
        spec.loader.exec_module(mod)
        return mod.main()
    finally:
        sys.argv = old


def test_construction_encroachment_and_flood(world):
    assert run("p2_detect_change", "--area", "testville", "--method", "landcover") == 0
    out = Path("outputs/testville")
    s = json.loads((out / "construction/summary.json").read_text())
    assert s["years"] == list(range(2017, 2024))
    assert s["new_construction_ha_total"] == 2.0            # two 1 ha blocks, no flicker
    first = load_layers(out / "construction/construction.npz")[1]["first_built_year"]
    assert first[105, 135] == 2020 and first[20, 20] == -1 and first[65, 65] == 0

    assert run("p3_flag_encroachment", "--area", "testville") == 0
    flags = pd.read_csv(out / "encroachment/flags.csv")
    assert len(flags) == 1 and flags.first_seen_year[0] == 2020     # only the one by the lake
    assert flags.lat[0] == pytest.approx(22.70, abs=0.01) and flags.lon[0] == pytest.approx(75.80, abs=0.01)

    assert run("p4_flood", "--area", "testville", "--years", "2025") == 0
    f = load_layers(out / "flood/flood.npz")[1]
    assert f["flood_frequency"][165, 115] == pytest.approx(1 / 3)   # flooded in 1 of 3 passes
    assert f["flood_frequency"][115, 115] == 0                      # the lake itself isn't a flood
    assert len(list((out / "flood/passes").rglob("*.npz"))) == 3

    world["sentinel-1-rtc"][0].assets["vv"].href = "/gone.tif"      # rerun must not download again
    assert run("p4_flood", "--area", "testville", "--years", "2025") == 0


def test_composite_uses_clearest_days_and_resumes(world, monkeypatch):
    from avlokan.data import composite, stac

    calls, real = [], stac.fresh_stack

    def flaky(tiles, aoi, bands):
        calls.append(tiles[0].id)
        if len(calls) == 2:
            raise OSError("connection reset")
        return real(tiles, aoi, bands=bands)

    monkeypatch.setattr(stac, "fresh_stack", flaky)
    monkeypatch.setattr("time.sleep", lambda s: None)
    bands, count, grid, n = composite.yearly_composite(AREA, 2025, max_scenes=3, cache_dir="cache", log=lambda m: None)
    assert n == 3 and "s2_18" not in calls                         # cloudiest day left out
    assert calls == ["s2_3", "s2_8", "s2_8", "s2_13"]              # retried once, then went on
    assert grid == GRID and bands["B02"].shape == GRID.shape
    assert np.allclose(bands["B02"], 0.08) and np.allclose(bands["B08"], 0.25)
    assert count[10, 10] == 2 and count[200, 200] == 3             # cloud masked where it was
    assert not Path("cache/testville_2025").exists()


def test_lake_survey_measures_like_the_original_and_only_fetches_new(world, monkeypatch):
    """Image-by-image results must equal the all-at-once pipeline's, since the
    two get mixed when an old record is updated."""
    from avlokan.analysis.timeseries import water_timeseries
    from avlokan.data import stac
    from avlokan.processing.lake import boundary_from_jrc
    from avlokan.survey import NoLakeHere, update_lake

    s2 = world["sentinel-2-l2a"]
    logs = []
    r = update_lake(AREA, "o", "2025-01-01", "2025-12-31", log=logs.append)
    assert r["scenes_total"] == 3 and r["method"] == "lake"          # the 35% cloudy one isn't fetched
    got = pd.read_csv("o/testville/water_timeseries.csv", parse_dates=["date"])
    items = stac.dedupe_by_day(stac.search_scenes(AREA, "2025-01-01", "2025-12-31"))
    ref = water_timeseries(stac.load_stack(items, AREA), method="lake",
                           lake_boundary=boundary_from_jrc(stac.load_jrc_occurrence(AREA, GRID)))
    pd.testing.assert_frame_equal(got, ref.reset_index(drop=True), check_dtype=False)

    fetched, real = [], stac.fresh_stack
    monkeypatch.setattr(stac, "fresh_stack", lambda it, *a, **k: (fetched.append(it[0].id), real(it, *a, **k))[1])
    late = s2[0].clone()
    late.id, late.datetime = "s2_new", datetime(2025, 3, 2, 5, 20, tzinfo=timezone.utc)
    s2.append(late)
    assert update_lake(AREA, "o", "2025-01-01", "2025-12-31", log=logs.append)["scenes_total"] == 4
    assert fetched == ["s2_new"]

    # One broken image is reported and skipped, and the rest are kept.
    bad = late.clone()
    bad.id, bad.datetime = "s2_bad", datetime(2025, 3, 7, 5, 20, tzinfo=timezone.utc)
    bad.assets["B03"].href = "/gone.tif"
    s2.append(bad)
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert update_lake(AREA, "o", "2025-01-01", "2025-12-31", log=logs.append)["scenes_total"] == 4
    assert any("failed" in m for m in logs)

    dry = AOI("nolake", "No lake", 22.7030, 75.8060, 0.002)
    with pytest.raises(NoLakeHere):
        update_lake(dry, "o", "2025-01-01", "2025-12-31", log=logs.append)


def test_landslide_run_proves_itself_first_then_looks_for_new_ones(world, monkeypatch):
    from avlokan.landslide import places
    from avlokan.panel.alerts import landslide_alerts

    make, utc = world["make"], timezone.utc
    yy, xx = np.mgrid[:H, :W]
    dem = (1500 - xx * 5.0).astype("float32")                       # a 27 degree slope down to the east
    world["cop-dem-glo-30"][:] = [make("dem2", datetime(2020, 1, 1, tzinfo=utc), {"data": dem})]
    old, new = (slice(PAD + 60, PAD + 72), slice(PAD + 40, PAD + 110)), (slice(PAD + 150, PAD + 160), slice(PAD + 50, PAD + 100))
    world["sentinel-2-l2a"].clear()
    green = {"B02": 300, "B03": 600, "B04": 400, "B08": 3600, "B11": 1500}
    soil = {"B02": 1000, "B03": 1300, "B04": 1800, "B08": 2200, "B11": 3000}
    for when, scars in ((datetime(2023, 8, 10), []), (datetime(2023, 9, 4), []), (datetime(2024, 8, 12), [old]), (datetime(2024, 9, 8), [old]),
                        (datetime(2025, 11, 5), [old]), (datetime(2025, 12, 1), [old]), (datetime(2026, 11, 6), [old, new]), (datetime(2026, 12, 2), [old, new])):
        bands = {}
        for k, v in green.items():
            bands[k] = np.full((H, W), v + 1000, "uint16")
            for m in scars:
                bands[k][m] = soil[k] + 1000
        world["sentinel-2-l2a"].append(make(f"h{when:%Y%m%d}", when.replace(hour=5, tzinfo=utc), bands | {"SCL": np.full((H, W), 4, "uint8")},
                                            {"eo:cloud_cover": 5.0, "s2:processing_baseline": "05.11"}))
    lon, lat = GRID.pixel_to_lonlat(66, 60)
    monkeypatch.setitem(places.HILLS, "testhill", AOI("testhill", "Test hill", 22.70, 75.80, 0.01))
    monkeypatch.setitem(places.EVENTS, "testhill", places.Event("2024-07-30", "Test slide", float(lat), float(lon), "https://example.org"))
    assert run("p5_landslide", "--place", "testhill", "--today", "2026-12-27") == 0
    s = json.loads(Path("outputs/testhill/landslide/summary.json").read_text())["runs"]
    assert s["test"]["passed"] and s["test"]["found"] == 1 and s["latest"]["found"] == 1      # the old scar isn't news
    a = sorted(landslide_alerts("testhill", "Test hill", Path("outputs/testhill")), key=lambda x: x["past"])
    assert [x["past"] for x in a] == [False, True]
    top = GRID.pixel_to_lonlat(155, 50)
    assert abs(a[0]["lat"] - top[1]) < .001 and abs(a[0]["lon"] - top[0]) < .001

    monkeypatch.setitem(places.HILLS, "testhill", AOI("testhill", "Test hill", 22.701, 75.80, 0.0095))    # frame moved
    assert run("p5_landslide", "--place", "testhill", "--today", "2026-12-27") == 0
    monkeypatch.setitem(places.EVENTS, "testhill", places.Event("2024-07-30", "Elsewhere", 22.7075, 75.8075, "https://example.org"))
    assert run("p5_landslide", "--place", "testhill", "--today", "2026-12-27") == 0
    assert not json.loads(Path("outputs/testhill/landslide/summary.json").read_text())["runs"]["test"]["passed"]
