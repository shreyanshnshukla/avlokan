"""Collect everything the training itself needs into a few files under 95 MB."""
import csv
import sys
import tarfile
from pathlib import Path

import numpy as np
from common import FIELDS
from PIL import Image

images, vecs, out = map(Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
rows = [(t.parent, r) for t in sorted(images.rglob("*.csv")) for r in csv.DictReader(t.open(encoding="utf-8"))]
rows.sort(key=lambda x: (x[1]["source"], x[1]["file"]))
with (out / "photos.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, ["id"] + FIELDS)
    w.writeheader()
    w.writerows({"id": r["source"] + "/" + r["file"]} | r for _, r in rows)
place = {r["source"] + "/" + r["file"]: i for i, (_, r) in enumerate(rows)}
for name in sorted({p.stem.rsplit("_", 1)[0] for p in vecs.rglob("*.npz")}):
    v = None
    for p in vecs.rglob(f"{name}_*.npz"):
        z = np.load(p)
        if v is None:
            v = np.zeros((len(rows), z["v"].shape[1]), "float16")
        v[[place[i] for i in z["ids"]]] = z["v"]
    for k in range(0, len(v), 40000):
        np.save(out / f"{name}_{k // 40000}.npy", v[k:k + 40000])
    print(name, v.shape, "missing", int((np.abs(v).sum(1) == 0).sum()))
n = 0
tar = None
for d, r in rows:                     # thumbnails of the freely licensed Commons photos, to check labels by eye
    if r["source"] != "commons":
        continue
    if n % 12000 == 0:
        if tar:
            tar.close()
        tar = tarfile.open(out / f"thumbs_{n // 12000}.tar", "w")
    t = Path("/tmp/t.jpg")
    im = Image.open(d / r["file"])
    im.thumbnail((150, 150))
    im.save(t, quality=72)
    tar.add(t, r["file"].replace("/", "_"))
    n += 1
if tar:
    tar.close()
