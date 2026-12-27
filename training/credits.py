"""Author and licence of the photos in look.txt, from Wikimedia Commons."""
import csv
import html
import json
import re
import sys
import time
from pathlib import Path

import requests
from common import AGENT

look = set((Path(__file__).parent / "look.txt").read_text().split())
rows = {r["title"]: r["file"] for t in Path(sys.argv[1]).rglob("*.csv") for r in csv.DictReader(t.open(encoding="utf-8")) if r["source"] == "commons" and r["file"] in look}
out, names = {}, sorted(rows)
for i in range(0, len(names), 40):
    r = requests.get("https://commons.wikimedia.org/w/api.php", headers=AGENT, timeout=60, params={"action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo",
                     "iiprop": "extmetadata|url", "titles": "|".join("File:" + n for n in names[i:i + 40])}).json()
    for p in r["query"]["pages"]:
        if not p.get("imageinfo"):
            continue
        m = p["imageinfo"][0]["extmetadata"]
        get = lambda k: html.unescape(re.sub(r"<[^>]+>", "", m.get(k, {}).get("value", ""))).strip()[:160]
        out[rows[p["title"][5:]]] = {"title": p["title"][5:], "author": get("Artist"), "licence": get("LicenseShortName"), "licence_url": get("LicenseUrl"),
                                     "about": get("ImageDescription"), "page": p["imageinfo"][0]["descriptionurl"]}
    time.sleep(1)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print(len(out), "of", len(rows))
