# Avlokan roadmap

Phases 0-3 plus a basic admin panel make a complete product. Later phases
extend it.

## Phase 0 — Foundation
- [x] Sentinel-2 pipeline via Planetary Computer, cloud masking, reflectance offset fix
- [ ] Sentinel-1 radar (sees through monsoon clouds)
- [ ] Elevation data (Copernicus DEM), Sentinel-5P (air pollution)
- [ ] Scheduled refresh every few days (Azure Functions)
- [ ] Geospatial database for detections and zones (PostGIS)

## Phase 1 — Water bodies
- [x] Water detection (MNDWI, fixed/Otsu), lake-aware cloud filtering
- [x] Area time series, seasonal peaks/lows, trend per year, before/after maps
- [x] First real run (Sirpur, 2023-2026): 158 scenes, pipeline works end to end
- [x] Outlier filter (haze / missed shadows)
- [x] Lake composition: open water / vegetation / bare inside a JRC boundary
- [x] Per-date diagnostic tool
- [x] Diagnose the dark-water miss (Sirpur 2023-10-06): index just under 0.0 inside the lake;
      whole-scene Otsu over-counts land, so not a fix
- [x] Compared `lake` vs `fixed` on 2017-2026: fixed misses dark water in dry months
      (2023 pre-monsoon low 6.3 vs 25.8 ha). `lake` is now the default.
- [x] Summaries measured inside the lake boundary, medians instead of maxima
- [x] Finding (Sirpur, 2017-2026): plants took over in 2022-23 (55% of the lake after the
      2022 monsoon, 73% in summer 2023), then receded to 19% by October 2026. Summers are
      still drier: 45 ha of open water in 2024-26 against 61 ha in 2017-19.
- [ ] Check that on the ground. Hyacinth and natural marsh look the same from space.
- [ ] Better lake outline: JRC misses the western marsh, so extent can't show loss there
- [x] Sirpur box verified; [ ] other lakes
- [x] Alert when a lake is below its normal size for the season, judged on earlier years only
- [ ] Validate against known figures (Ramsar/municipal records)

## Shared
- [x] Yearly cloud-free composites (dry season, median, cloud-masked)

## Phase 2 — Construction detection (first real ML)
- [x] Labels from ESA WorldCover 2021; spatially split training patches
- [x] U-Net (sized for RTX 3050), Dice+BCE, early stopping on val IoU
- [x] Sliding-window inference; rule-based (NDBI) baseline for comparison
- [x] Change detection with persistence; new construction per year; map
- [x] Quick route: published yearly land cover, 2017-2023
- [x] Resumable composites from the 8 clearest days
- [ ] First real training run on Indore; beat the index baseline
- [ ] Azure ML for larger runs; growth per ward

## Phase 3 — Encroachment and illegal construction
- [x] Water-body zones + buffer from JRC (all lakes, ponds, rivers in the area)
- [x] Custom zones from GeoJSON (green belts, master-plan zones)
- [x] Flags: location, size, first-seen year, confidence, "flagged_for_review"; CSV + GeoJSON + map
- [ ] Real buffer widths from applicable rules; sourced zone boundaries
- [ ] Remote-area monitoring: forests, hills, river islands

## Phase 4 — Floods
- [x] Flood mapping from Sentinel-1 RTC radar (despeckle, threshold, minus permanent water)
- [x] Flood frequency across monsoons; single-event maps
- [x] Screening risk: flood history + relative elevation + slope (Copernicus DEM); guidance per level
- [x] Link to Phase 2: new construction in high-risk areas
- [ ] First real run; check against known flood events
- [ ] Rainfall; construction blocking natural drainage

## Phase 5 — Landslides
- [ ] Susceptibility maps (slope, soil, vegetation loss, rainfall)
- [ ] Fresh landslide scars after heavy rain (showcase region: Uttarakhand / Western Ghats)

## Phase 6 — More environmental risks
- [ ] Green cover loss, illegal sand mining, garbage dumps
- [ ] Urban heat islands, air pollution (NO₂), crop stress, fires

## Phase 7 — Prevention and caution engine
- [x] Outlook for next summer's open water. Sirpur, each summer predicted from the others: off by 12 ha
      from post-monsoon water and 9 ha from winter water, against 19 ha for assuming a usual summer. Replayed
      as it would have run, it warned before 2023 and 2026 but missed 2025.
- [x] Plain-language briefing built only from measured numbers
- [ ] Risk score per area; caution advice per zone; pre-monsoon reports
- [ ] **Sanjaya**: AI assistant in the panel that explains findings in plain language (Azure OpenAI)

## Phase 8 — Admin panel
- [x] Map with layers, before/after slider, timeline
- [x] Alert queue: check, confirm, dismiss, with a permanent record
- [x] Surveys and updates started from the panel; only new images are fetched
- [x] Read-only copy for sharing
- [ ] Logins and roles, needed before it goes online (admin, reviewer, department official)

## Phase 9 — Official notifications (human-approved only)
- [x] Printable report and email draft, only after someone confirms
- [ ] Report: before/after images, coordinates, dates, area, confidence
- [ ] Route to the right department; email/SMS; status tracking

## Phase 10 — Public side (optional)
- [ ] Location risk check before buying land
- [ ] Citizen reports cross-checked by satellite
- [ ] Public map of verified violations
