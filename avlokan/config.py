"""Project-wide configuration: areas of interest and data settings.

Coordinates are WGS84 (EPSG:4326). Each area of interest (AOI) is a centre
point plus a padding in degrees, which becomes a bounding box. Padding is
deliberately generous so the whole water body (and a margin of land around
it) is inside the box. Tighten it once you've checked the box on a map.

To verify or adjust an AOI, run:
    python scripts/run_water_timeseries.py --lake <key> --show-bbox
and paste the printed bbox into https://geojson.io or Google Maps.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AOI:
    key: str
    name: str
    lat: float
    lon: float
    pad_deg: float
    notes: str = ""
    verified: bool = False  # flip to True once the bbox has been checked on a map
    tags: tuple[str, ...] = field(default_factory=tuple)
    seed: tuple[float, float] | None = None  # a point in the water: only the lake there counts

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """(min_lon, min_lat, max_lon, max_lat)"""
        return (
            round(self.lon - self.pad_deg, 5),
            round(self.lat - self.pad_deg, 5),
            round(self.lon + self.pad_deg, 5),
            round(self.lat + self.pad_deg, 5),
        )


# Indore water bodies for Phase 1.
# Sources: Wikipedia / Ramsar site pages. Sirpur's Wikipedia longitude has a
# typo (78.8 E); the lake is in west Indore at ~75.81 E. Positions that are not
# `verified` are only where to start looking: see avlokan/places.py.
LAKES: dict[str, AOI] = {
    "sirpur": AOI(
        key="sirpur",
        name="Sirpur Lake",
        lat=22.7006,
        lon=75.8128,
        pad_deg=0.015,
        notes="Ramsar wetland in west Indore. Box checked against the first real run (Oct 2026).",
        verified=True,
        tags=("lake", "ramsar"),
    ),
    "bilawali": AOI(
        key="bilawali",
        name="Bilawali Lake",
        lat=22.662,
        lon=75.875,
        pad_deg=0.015,
        notes="South Indore, off Khandwa Road. Published coordinates (22.633, 75.833) are rounded to the minute and "
              "miss it; this is a starting point for places.locate, which looks the lake up in the water record.",
        tags=("lake",),
    ),
    "yeshwant_sagar": AOI(
        key="yeshwant_sagar",
        name="Yeshwant Sagar",
        lat=22.804,
        lon=75.6956,
        pad_deg=0.04,
        notes="Reservoir NW of Indore; Ramsar site 2495 (823 ha on its information sheet).",
        tags=("reservoir", "ramsar"),
    ),
    "pipliyapala": AOI(
        key="pipliyapala",
        name="Pipliyapala Lake (Regional Park)",
        lat=22.677,
        lon=75.856,
        pad_deg=0.01,
        notes="Lake in the Regional Park. Starting point from Wikipedia; places.locate finds the lake itself.",
        tags=("lake", "urban"),
    ),
}


# City-scale areas for construction, encroachment and flood work (Phases 2-4).
# Indore: ~24 x 24 km around the centre, covering the urban area and its edge.
AREAS: dict[str, AOI] = {
    "indore": AOI(
        key="indore",
        name="Indore city",
        lat=22.7196,
        lon=75.8577,
        pad_deg=0.11,
        notes="City + growth fringe. Check coverage with --show-bbox before long runs.",
        tags=("city",),
    ),
}


def get_area(key: str) -> AOI:
    """Look up a city area or a lake by key."""
    if key in AREAS:
        return AREAS[key]
    if key in LAKES:
        return LAKES[key]
    raise KeyError(f"unknown area {key!r}; known: {', '.join(list(AREAS) + list(LAKES))}")


@dataclass(frozen=True)
class DataSettings:
    stac_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    collection: str = "sentinel-2-l2a"
    # Bands we need: visible for RGB previews, NIR + SWIR for water indices,
    # SCL (scene classification) for cloud masking.
    bands: tuple[str, ...] = ("B02", "B03", "B04", "B08", "B11", "SCL")
    resolution_m: int = 10
    crs: str = "EPSG:32643"  # UTM zone 43N, covers Indore; metres
    max_scene_cloud_pct: float = 30.0  # scene-level filter before download
    min_valid_fraction: float = 0.8  # AOI-level: drop dates with >20% masked


DATA = DataSettings()

# Sentinel-2 Scene Classification (SCL) classes treated as clear ground/water.
# 2 dark area, 4 vegetation, 5 bare soil, 6 water, 7 unclassified.
# Excluded: 0 no data, 1 saturated, 3 cloud shadow, 8/9 cloud, 10 cirrus, 11 snow.
SCL_CLEAR_CLASSES: tuple[int, ...] = (2, 4, 5, 6, 7)
