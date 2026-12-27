"""Photos from Wikimedia Commons by category. A category is only a hint; the
labels are cleaned later. Usage: get_commons.py OUT part parts"""
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from common import AGENT, shrink, write_rows

API = "https://commons.wikimedia.org/w/api.php"
BAD_CAT = re.compile(r"map|diagram|icon|art\b|in art|simulation|\bsign|logo|stamp|painting|drawing|memorial|protect|mitigat|\bby |\b1[5-9]\d\d|people|"
                     r"relief camp|rescue|politic|satellite|animal|video|chart|document|level mark|monument|fire (?:station|engine|department|brigade|truck|fighter)|firefight", re.I)
BAD_FILE = re.compile(r"map|karte|carte|diagram|chart|graph|poster|logo|stamp|1[5-9][0-6]\d|satellite|landsat|modis|sentinel|NASA|engraving|painting|drawing|"
                      r"lithograph|minister|meeting|ceremony|distribut|interact|\.svg|\.gif|\.tif|plan of|coat of arms", re.I)
SA = ["India", "Nepal", "Pakistan", "Bangladesh", "Sri Lanka", "Bhutan"]
WORLD = ["Italy", "Japan", "the Philippines", "the United States", "Indonesia", "Taiwan", "China", "Colombia", "Peru", "Brazil", "Switzerland", "Austria", "Norway",
         "New Zealand", "Canada", "Vietnam", "Malaysia", "Mexico", "Slovenia", "Germany", "France", "Turkey", "Ecuador", "Costa Rica", "Australia", "Kenya", "Spain",
         "Portugal", "Chile", "Greece", "the United Kingdom", "Thailand", "Russia", "South Korea", "Iceland", "Uganda", "Rwanda", "Guatemala", "Haiti", "Honduras"]
PLACES = ["Kerala", "Maharashtra", "Karnataka", "Tamil Nadu", "Uttarakhand", "Himachal Pradesh", "Rajasthan", "Madhya Pradesh", "Uttar Pradesh", "West Bengal", "Assam",
          "Meghalaya", "Sikkim", "Odisha", "Gujarat", "Punjab, India", "Telangana", "Bihar", "Jharkhand", "Nagaland", "Goa", "Ladakh", "Jammu and Kashmir"]


def plan():
    jobs = []
    for c in SA + WORLD:
        k = c.replace("the ", "")
        big = c in SA
        jobs += [("landslide", k, f"Landslides in {c}", 10, 2, 110 if big else 40), ("flood", k, f"Floods in {c}", 9, 2, 60 if big else 26),
                 ("fire", k, f"Wildfires in {c}", 9, 2, 40 if big else 26), ("damage", k, f"Earthquake damage in {c}", 9, 2, 30),
                 ("damage", k, f"Collapsed buildings in {c}", 8, 1, 16), ("crack", k, f"Cracks in {c}", 12, 2, 24), ("fire", k, f"Building fires in {c}", 6, 1, 10)]
    jobs += [("flood", "India", f"{y} floods in India", 10, 2, 16) for y in range(2005, 2027)]
    jobs += [("landslide", "India", c, 20, 1, 40) for c in ("2024 Wayanad landslides", "Landslides in Uttarakhand", "Landslides in Kerala", "Landslides in Himachal Pradesh")]
    jobs += [("fire", "any", c, 25, 2, 60) for c in ("Forest fires", "Wildfires", "Crown fires", "Ground fires", "Smoke from wildfires", "Grass fires", "Burning houses", "Stubble burning")]
    jobs += [("crack", "any", c, 40, 2, 120) for c in ("Cracked walls", "Cracked buildings", "Cracks in walls", "Cracks in concrete", "Cracks in plaster", "Wall cracks", "Masonry cracks",
                                                       "Crack monitoring", "Cracks (road)", "Damaged walls")]
    for s in PLACES:
        jobs += [("ordinary", f"IN:{t}:{s}", c.format(s), 7, 1, 14) for t, c in [
            ("village", "Villages in {}"), ("road", "Roads in {}"), ("hill", "Hills of {}"), ("river", "Rivers of {}"), ("house", "Houses in {}"), ("lake", "Lakes of {}"),
            ("street", "Streets in {}"), ("forest", "Forests of {}"), ("temple", "Temples in {}"), ("mountain", "Mountains of {}")]]
    for c in ["Quarries in India", "Construction sites in India", "Rice fields in India", "Tea plantations in Munnar", "Ghats in Varanasi", "Markets in India", "Mountain roads in India",
              "Railway stations in Madhya Pradesh", "Brick kilns in India", "Slums in India", "Monsoon in India", "Rain in India", "Dams in India", "Waterfalls of India", "Beaches of India"]:
        jobs.append(("ordinary", "IN:" + c, c, 14, 2, 40))
    for c in ["Mountain roads", "Dirt roads", "Terraced fields", "Rivers", "Scree", "Badlands", "Construction sites", "Quarries", "Ruins", "Swimming pools", "Living rooms", "Walls",
              "Brick walls", "Concrete walls", "Peeling paint", "Plaster walls", "White walls", "Dogs", "Portrait photographs", "Food", "Automobiles", "Gravel", "Sunsets", "Fog", "Clouds",
              "Mist in mountains", "Campfires", "Bonfires", "Candles", "Street lights at night", "Fireworks", "Chimneys", "Smoke", "Steam", "Autumn forests", "Snow-covered mountains",
              "Glaciers", "Wet roads", "Puddles", "Lakes", "Reservoirs", "Harbours", "Rice paddies", "Demolition", "Abandoned buildings", "Landfills", "Excavations", "Deserts",
              "Tiled floors", "Tree bark", "Dry lakes", "Mudcracks", "Marble", "Selfies", "Screenshots", "Documents"]:
        jobs.append(("ordinary", "W:" + c, c, 16, 2, 36))
    return jobs


S = requests.Session()
S.headers.update(AGENT)


def ask(**q):
    for i in range(6):
        try:
            r = S.get(API, params={"action": "query", "format": "json", "formatversion": 2, "maxlag": 5} | q, timeout=40)
            if r.status_code == 200 and "error" not in r.json():
                return r.json().get("query", {})
            time.sleep(float(r.headers.get("retry-after", 3 * (i + 1))))
        except (requests.RequestException, ValueError):
            time.sleep(3 * (i + 1))
    return {}


def files(cat):
    q = ask(generator="categorymembers", gcmtitle="Category:" + cat, gcmtype="file", gcmlimit=100, prop="imageinfo", iiprop="url|mime|size", iiurlwidth=500)
    out = []
    for p in q.get("pages", []):
        i = (p.get("imageinfo") or [{}])[0]
        if i.get("mime") == "image/jpeg" and i.get("width", 0) >= 500 and not BAD_FILE.search(p["title"]):
            out.append((p["title"][5:], i["thumburl"]))
    return out


def walk(cat, per, depth, cap, rng):
    got = files(cat)
    rng.shuffle(got)
    got = got[:per]
    if depth and len(got) < cap:
        subs = [c["title"][9:] for c in ask(list="categorymembers", cmtype="subcat", cmlimit=200, cmtitle="Category:" + cat).get("categorymembers", [])]
        subs = [s for s in subs if not BAD_CAT.search(s)]
        rng.shuffle(subs)
        for s in subs[:14]:
            if len(got) >= cap:
                break
            got += walk(s, per, depth - 1, cap - len(got), rng)
    return got[:cap]


def main(out: Path, part: int, parts: int):
    rows, seen = [], set()
    todo = plan()[part::parts]

    def save(a):
        k, (label, group, _, _, _, _), title, url = a
        to = out / f"commons{part}" / f"{k:06d}.jpg"
        for i in range(4):
            try:
                r = S.get(url, timeout=40)
                if r.status_code == 200:
                    return {"file": str(to.relative_to(out)), "source": "commons", "label": label, "group": group, "split": "", "title": title, "url": url.split("?")[0]} if shrink(r.content, to) else None
                time.sleep(float(r.headers.get("retry-after", 2 * (i + 1))))
            except requests.RequestException:
                time.sleep(2 * (i + 1))
        return None

    n = 0
    with ThreadPoolExecutor(5) as pool:
        for j, job in enumerate(todo):
            batch = []
            for t, u in walk(job[2], job[3], job[4], job[5], random.Random(job[2])):
                if t not in seen:
                    seen.add(t)
                    batch.append((n, job, t, u))
                    n += 1
            rows += [r for r in pool.map(save, batch) if r]
            if j % 20 == 0:
                print(j, "of", len(todo), len(rows), "photos", flush=True)
    write_rows(out / f"commons{part}.csv", rows)
    print(len(rows), flush=True)


if __name__ == "__main__":
    o = Path(sys.argv[1])
    o.mkdir(parents=True, exist_ok=True)
    main(o, int(sys.argv[2]), int(sys.argv[3]))
