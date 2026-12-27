"""Cracked walls photographed with phones (Mendeley hxrry6krs7, CC BY 4.0) and
concrete surfaces with and without cracks (Ozgenel, CC BY 4.0)."""
import io
import random
import sys
import zipfile
from pathlib import Path

import requests
from common import AGENT, shrink, write_rows

WALLS = "https://data.mendeley.com/public-api/zip/hxrry6krs7/download/1"
HF = "https://huggingface.co/api/datasets/mohammadnajeeb/concrete_crack_images/parquet"


def main(out: Path):
    rows, z = [], out / "walls.zip"
    with requests.get(WALLS, headers=AGENT, stream=True, timeout=120) as r:
        r.raise_for_status()
        with z.open("wb") as f:
            for part in r.iter_content(1 << 20):
                f.write(part)

    def unpack(archive):
        for n in archive.namelist():
            if n.lower().endswith(".zip"):
                yield from unpack(zipfile.ZipFile(io.BytesIO(archive.read(n))))
            elif n.lower().endswith((".jpg", ".jpeg", ".png")):
                yield n, archive.read(n)

    for i, (n, data) in enumerate(unpack(zipfile.ZipFile(z))):
        to = out / "walls" / f"{i:04d}.jpg"
        if shrink(data, to):
            rows.append({"file": str(to.relative_to(out)), "source": "walls", "label": "crack", "group": f"walls{i // 40}", "split": "train", "title": n, "url": ""})
    z.unlink()
    print(len(rows), "wall cracks", flush=True)
    try:
        import pyarrow.parquet as pq

        j = requests.get(HF, headers=AGENT, timeout=60).json()
        print(str(j)[:500], flush=True)
        urls = next(iter(next(iter(j.values())).values()))
        t = pq.read_table(io.BytesIO(requests.get(urls[0], headers=AGENT, timeout=600).content))
        print(t.schema, flush=True)
        name = next(c for c in t.column_names if "label" in c.lower() or "class" in c.lower())
        img = next(c for c in t.column_names if "image" in c.lower())
        order = list(range(t.num_rows))
        random.Random(3).shuffle(order)
        got = {}
        for i in order:
            y = t[name][i].as_py()
            if got.get(y, 0) >= 700:
                continue
            to = out / "concrete" / f"{y}_{i}.jpg"
            if shrink(t[img][i].as_py()["bytes"], to):
                got[y] = got.get(y, 0) + 1
                rows.append({"file": str(to.relative_to(out)), "source": "concrete", "label": f"concrete{y}", "group": f"concrete{i % 9}", "split": "train", "title": str(y), "url": ""})
        print(got, flush=True)
    except Exception as e:
        print("concrete set skipped:", repr(e)[:400], flush=True)
    write_rows(out / "cracks.csv", rows)


if __name__ == "__main__":
    o = Path(sys.argv[1])
    o.mkdir(parents=True, exist_ok=True)
    main(o)
