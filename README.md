# Avlokan

**Divya Drishti for every city.**

Like Sanjaya, who watched the whole of Kurukshetra from afar and reported to
the king, Avlokan (अवलोकन, *observation*) watches a city and its surroundings
from space. It detects risks and violations with machine learning (shrinking
lakes, encroachment, new construction in protected zones, floods,
landslides) and gives officials an admin panel to review findings and act.

It runs on free Sentinel satellite data, so it's affordable for the
tier-2 cities that don't have a monitoring system today.

> Status: Sirpur Lake surveyed 2017-2026 on real imagery. City-wide
> construction, encroachment and flood code is tested but still needs its
> first real run. See [docs/ROADMAP.md](docs/ROADMAP.md).


## The public site

**https://shreyanshnshukla.github.io/avlokan/** is built from `web/` by `scripts/build_site.py`. It is separate from the
admin panel and never contains unconfirmed finds.

| Page | What it does | Where it runs |
|---|---|---|
| Today | Official warnings (SACHET), rain in 26 hill districts, earthquakes, news | GitHub Actions every six hours, earthquakes live |
| 3D map | Any place as a true-to-scale model with slope, streams and rain; Wayanad and Dharali before and after | The visitor's browser |
| Lakes | 17 lakes in nine cities against their usual level for the date, since 2017 | GitHub Actions, which measures each new Sentinel-2 image |
| Check a photo | Landslide, flood, fire, damage, crack or nothing unusual, and where in the photo | The visitor's browser; the photo is never uploaded |
| Be ready | What to do, in English and Hindi, and a slope to try to hold | Works without a signal once opened |

    python scripts/build_site.py --serve         build it with today's data and open it on this computer
    python scripts/update_lakes.py               measure new lake images and add them to the built site
    python scripts/build_3d.py --place wayanad   cut the 3D model again from a finished landslide run

`.github/workflows/site.yml` publishes to the `gh-pages` branch. GitHub pauses scheduled runs after 60 days without a
commit; one click on the Actions tab starts them again.

The photo check was taught with about 28,000 photos and tested on 3,121 others: 95% of its answers are right.
[training/README.md](training/README.md) says how, and from which photos. They allow no commercial use, so the trained
files in `web/photo/` don't either.

## Start it

**Windows:** double-click `start.bat`. It sets itself up the first time, then
opens the panel. Anywhere else: `pip install -r requirements.txt`, then
`python scripts/panel.py`.

From the panel you can:

- **Survey a place** with one button, watch it progress, stop and continue later.
  For a lake already surveyed, *Get new images* fetches only what is new.
- **Compare** dated satellite pictures, and read nine years of a lake as one
  stripe per clear satellite image.
- **Review alerts.** Each compares a season only with the same season in earlier
  years. A person must confirm a finding, with a name and a note, before its
  report can be marked as sent. Nothing is ever sent automatically.
- **See the outlook for next summer**, with how far off it has been before. It
  is only shown for a lake where it clearly beats assuming a usual summer.

There are no logins, so the panel only answers on this computer. To show it to
people, `python scripts/export_site.py` writes a read-only copy to `site/` that
any web host can serve; reviewers' names and notes are left out.

---

## Phase 1: how much water do Indore's lakes hold, and is it shrinking?

For each lake, Avlokan:

1. Finds every Sentinel-2 image since 2017 on Microsoft Planetary Computer
   (free, no key needed).
2. Masks clouds and shadows using the scene classification layer.
3. Removes the 2022 reflectance offset ESA introduced, so the time series
   doesn't jump.
4. Detects water with MNDWI (fixed or Otsu threshold).
5. Rejects dates where clouds cover part of the lake itself (a small cloud
   over water would otherwise look like the lake shrinking).
6. Rejects outliers: single dates that jump far from their neighbours
   (thin haze or cloud shadows the satellite's own mask missed).
7. Splits the lake into **open water, vegetation (weeds) and bare ground**
   inside a fixed lake boundary from JRC Global Surface Water (40 years of
   records). Open water alone can't tell a shrinking lake from a weedy one.
8. Compares like with like: post-monsoon peaks and pre-monsoon lows per year,
   plus trends in hectares/year.

Lakes configured: Sirpur, Bilawali, Yeshwant Sagar, Pipliyapala
([avlokan/config.py](avlokan/config.py)).

### Outputs (per lake, in `outputs/<lake>/`)

| File | What it is |
|---|---|
| `water_timeseries.csv` | Every date: open water, vegetated, bare, lake extent (ha), cloud-free share, outlier, usable |
| `yearly_summary.csv` | Per year: open-water peak/low, post-monsoon lake extent, weed share |
| `water_timeseries.png` | Open water over time (removed outliers shown as red x) |
| `lake_composition.png` | Monthly: open water vs vegetation vs bare ground inside the lake |
| `before_after.png` | Earliest vs latest post-monsoon image: water (blue), weeds (green), boundary (yellow) |
| `report.json` | Trends and run metadata |

### Reading the numbers

- **Lake extent falling** (post-monsoon) → the lake is actually shrinking.
- **Open water falling, extent steady** → it's getting weedier, not smaller.
- **Extent is only reported post-monsoon.** In summer, grass on the dry bed
  looks like weeds from space.

---

## Setup

Python 3.10 or 3.11 recommended.

```bash
git clone https://github.com/shreyanshnshukla/avlokan.git
cd avlokan
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest -q          # all should pass
```

On Windows, if `rasterio` fails to install with pip, install it via conda
(`conda install -c conda-forge rasterio`) and rerun.

## Run

```bash
# 1. Check the lake box on a map first (paste the output into geojson.io)
python scripts/run_water_timeseries.py --lake sirpur --show-bbox

# 2. Run one lake (start small: a couple of years)
python scripts/run_water_timeseries.py --lake sirpur --start 2023-01-01

# 3. Full history for every lake
python scripts/run_water_timeseries.py --lake all
```

Options: `--index mndwi|ndwi`, `--method lake|fixed|otsu`, `--threshold 0.0`,
`--start`, `--end`, `--out`, `--no-jrc` (build the boundary from the run's own
history instead).

**`--method lake`** (default; needs the JRC boundary, falls back to `fixed` without it): strict 0.0 threshold
outside the lake; inside it, a pixel is water if its index is above -0.15 or
the satellite's own classifier calls it water, and never if it's vegetation.
Built for dark, algae-rich water like Sirpur's, which sits just under 0.0.
Wet mud at the edge of a drying lake may be counted as water.
Avoid `--method otsu` on lakes in cities: it can count land as water.

Re-summarise an existing run after updating the code (no downloads):

```bash
python scripts/resummarize.py --lake sirpur --out outputs
```

Diagnose a single date (why was water missed or over-counted?):

```bash
python scripts/diagnose_date.py --lake sirpur --date 2023-10-06
```

It compares the satellite's own cloud/shadow labels, two water indices and
two thresholds, and prints the likely cause.

Or open the walkthrough notebook:
[notebooks/01_water_bodies_indore.ipynb](notebooks/01_water_bodies_indore.ipynb).
It runs offline on synthetic data first, then on real imagery.

## Phases 2-4: the city

`python scripts/run_city.py` runs the quick route for Indore (about 24 x 24 km):

| Step | How | Output in `outputs/indore/` |
|---|---|---|
| New construction, 2017-2023 | Published 10 m yearly land cover | `construction/` |
| Construction near water | Water bodies + buffer, and your own `zones/` | `encroachment/flags.csv` |
| Flood history and risk | Sentinel-1 radar + Copernicus elevation | `flood/` |

New construction must still be there a year later to count. Flags are
candidates for review, never findings of illegality, and the 30 m buffer is a
working value, not a legal one.

**Our own model, for 2024 onwards.** The land cover stops at 2023. The U-Net
learns from ESA WorldCover 2021 and can map any year:

```bash
python scripts/build_composites.py --area indore --years 2021,2024,2026   # 8 clearest days per year
pip install -r requirements-ml.txt                                       # read the file first
python scripts/p2_make_dataset.py --area indore --year 2021
python scripts/p2_train.py --data data/p2/indore_2021.npz
python scripts/p2_detect_change.py --area indore --years 2021,2024,2026
```

One flood event: `python scripts/p4_flood.py --area indore --event 2025-08-14`

## Project layout

```
avlokan/
  config.py            lakes (AOIs) and data settings
  data/stac.py         search + load Sentinel-2 from Planetary Computer
  data/synthetic.py    fake image stacks for tests and offline demos
  processing/          reflectance, water indices, cloud mask, water mask
  analysis/            time series, seasonal summary, trends
  viz/                 charts and before/after maps
  pipeline.py          end-to-end run for one lake
  geo.py               grid metadata, save/load layers
  data/composite.py    yearly cloud-free composites (Phases 2-4)
  construction/        Phase 2: labels, patches, U-Net, training, change
  encroachment/        Phase 3: zones, flags
  flood/               Phase 4: radar flood mapping, terrain risk
  panel/               Phases 8-9: alerts, decision log, reports, web page
scripts/               command-line entry points (p2_*, p3_*, p4_* per phase)
zones/                 your restricted-zone GeoJSON files (Phase 3)
notebooks/             walkthroughs
tests/                 unit + end-to-end tests (offline)
docs/ROADMAP.md        all phases
```

## Caveats

- Sirpur's box is verified. The other lake boxes are from public sources and
  not yet checked; Pipliyapala's centre is approximate. `report.json` says `bbox_verified: false`
  until you flip `verified=True` in `config.py`.
- Sentinel-2 is 10 m per pixel: good for lakes and colonies, not single
  buildings.
- Area is what the satellite sees as open water. Lakes covered in weeds
  or hyacinth read as smaller than their actual extent.

- The Sirpur outline is where water was recorded since 1984. The western marsh,
  always under plants, falls outside it, so "lake extent" can't show loss there.

## Data credits

Land cover: Impact Observatory, Microsoft and Esri, 10m Annual Land Use Land
Cover, CC BY 4.0. Panel background: Esri World Imagery. Map library: Leaflet.
Typeface: Anek by Ek Type, OFL.

Contains modified Copernicus Sentinel data, accessed via Microsoft Planetary
Computer.

## Where the lakes are

Published coordinates for Indore's lakes are rounded or wrong, so Avlokan looks each lake up in the JRC water record
(water seen from space since 1984) and draws its frame around what it finds. The same step lists every other lake of
8 ha or more in the city; pick one in the panel to survey it. The result is `outputs/lakes.json`; change a lake's
`name` there and it stays. To look again: `python scripts/find_lakes.py --again`.

"Survey everything" in the panel runs the city and the four main lakes one after another. A failure in one place
doesn't stop the rest, and Windows is kept awake until it is done.

Started with `start.bat`, Avlokan runs in the background: closing the window or the browser tab doesn't interrupt a
survey. Use "Close Avlokan" at the top of the page to stop it.

## Phase 5: landslides and the mountains

**Finding landslides** (`python scripts/p5_landslide.py --place wayanad`). Compares cloud-free pictures of the same months
in two years and keeps patches where plants vanished, that contain steep ground, and that fall far enough for their
length. It then follows the water downhill, adds the debris along the way, and counts built-up land beside it, reached or not.
Each area is first tested on a disaster whose position others published. Wayanad (30 July 2024) was found at the first
try. Dharali (5 August 2025) was missed at first; following the stream, looking for freshly bright ground, ignoring the
snow line and asking for bare ground in every image were added because of it. So Dharali shows the method can see such a
flow, not how often it would. New roads, quarries and cleared plantations look similar, so every find is only a candidate.

**Rain watch** (`python scripts/p5_rain.py`). Reads the forecast for 26 landslide districts and compares each place with
its own past monsoons in the same weather model. On seven deadly landslides from 2022 to 2025 it reached Warning before
2 and Watch before 5, so it is a list of places to look at and can't be sent to anyone. The official forecast is the
Geological Survey of India's, at bhusanket.gsi.gov.in.

**Telling an office.** A person confirms a finding, then the panel prepares the letter, the evidence (report with before
and after pictures, map pin, CAP 1.2 draft) and the contact, with where that contact was published. The person sends it
from their own mail. Avlokan never sends by itself: only official agencies may issue disaster alerts in India, and a
false one does harm. Past disasters and rain warnings can't be sent at all.

Rain data: Open-Meteo.com (CC BY 4.0, free for non-commercial use).

