"""MEDIC (Alam et al. 2022, CC BY-NC-SA 4.0): photos from social media during
disasters, labelled by people. Streams the 10.9 GB archive, keeps small copies
of a balanced part, and maps its labels to ours."""
import csv
import io
import random
import sys
import tarfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import requests
from common import AGENT, shrink, write_rows

URL = "https://ndownloader.figshare.com/files/50615892"
MOST = {"landslide": 99999, "flood": 3500, "fire": 3500, "damage": 4000, "ordinary": 7000}


def label(r):
    kind, bad = r["disaster_types"].strip().lower(), r["damage_severity"].strip().lower()
    if kind in ("landslide", "flood", "fire"):
        return kind
    if kind in ("earthquake", "hurricane") and bad.startswith("severe") and "infra" in r["humanitarian"].lower():
        return "damage"
    if kind.startswith("not") and bad.startswith("little"):
        return "ordinary"
    return None


def main(out: Path):
    raw, tables, jobs, n = out / "all", {}, {}, 0
    with requests.get(URL, headers=AGENT, stream=True, timeout=120) as r, ProcessPoolExecutor(4) as pool:
        r.raise_for_status()
        r.raw.decode_content = False
        with tarfile.open(fileobj=r.raw, mode="r|gz") as tar:
            waiting = []
            for m in tar:
                if not m.isfile():
                    continue
                low = m.name.lower()
                if low.endswith(".tsv"):
                    tables[Path(m.name).name] = tar.extractfile(m).read().decode("utf-8", "replace")
                    print("table", m.name, flush=True)
                elif low.endswith((".txt", ".md")) and m.size < 60000:
                    (out / Path(m.name).name).write_bytes(tar.extractfile(m).read())
                elif low.endswith((".jpg", ".jpeg", ".png")) and m.size < 25e6:
                    to = raw / f"{n // 1000:03d}" / f"{n:06d}.jpg"
                    jobs[m.name] = (to, pool.submit(shrink, tar.extractfile(m).read(), to))
                    waiting.append(jobs[m.name][1])
                    n += 1
                    if n % 5000 == 0:
                        print(n, "photos", flush=True)
                    if len(waiting) > 400:
                        [w.result() for w in waiting[:200]]
                        del waiting[:200]
    at = {}
    for name, (to, job) in jobs.items():
        if job.result():
            parts = name.split("/")
            for k in range(len(parts)):
                at["/".join(parts[k:])] = to
    rows, seen, missed = [], Counter(), 0
    for name, text in tables.items():
        split = next((s for s in ("train", "dev", "test") if s in name.lower()), None)
        if not split or "medic" not in name.lower():
            continue
        for r in csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
            seen[split, r["disaster_types"], r["damage_severity"]] += 1
            y = label(r)
            if y:
                f = at.get(r["image_path"].strip().lstrip("/"))
                if f is None:
                    missed += 1
                else:
                    rows.append({"file": str(f.relative_to(out)), "source": "medic", "label": y, "group": r["event_name"], "split": split,
                                 "title": r["image_id"], "url": ""})
    print(dict(seen), "not found:", missed, flush=True)
    random.Random(7).shuffle(rows)
    keep, count = [], Counter()
    for r in rows:
        most = MOST[r["label"]] if r["split"] == "train" else (99999 if r["label"] == "landslide" else 700)
        if count[r["split"], r["label"]] < most:
            count[r["split"], r["label"]] += 1
            keep.append(r)
    wanted = {r["file"] for r in keep}
    for f in raw.rglob("*.jpg"):
        if str(f.relative_to(out)) not in wanted:
            f.unlink()
    print(dict(count), flush=True)
    write_rows(out / "medic.csv", keep)


if __name__ == "__main__":
    o = Path(sys.argv[1])
    o.mkdir(parents=True, exist_ok=True)
    main(o)
