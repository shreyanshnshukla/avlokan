"""Second pass with SigLIP 2: cropped and mirrored versions of every training
photo, and the mean of its 196 picture patches, which lets a small linear layer
say where in the photo something is. For the photos in look.txt all patches are
kept, with a larger copy, to check that by eye. Usage: views.py IMAGES OUT part parts"""
import csv
import random
import sys
from pathlib import Path

import numpy as np
import requests
from common import AGENT
from embed import MODELS
from PIL import Image

REPO, _, MEAN, STD, _ = MODELS["siglip2"]


def ready(im):
    return ((np.asarray(im.resize((224, 224), Image.BILINEAR), "float32") / 255 - .5) / .5).transpose(2, 0, 1).astype("float32")


def crop(im, r):
    k, a = r.uniform(.35, 1), np.exp(r.uniform(-.25, .25))
    w, h = min(im.width, round(im.width * (k ** .5) * a)), min(im.height, round(im.height * (k ** .5) / a))
    x, y = r.randint(0, im.width - w), r.randint(0, im.height - h)
    im = im.crop((x, y, x + w, y + h))
    return im.transpose(Image.FLIP_LEFT_RIGHT) if r.random() < .5 else im


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def main(images: Path, out: Path, part: int, parts: int):
    import onnxruntime as ort

    f = Path("/tmp/m.onnx")
    r = requests.get(f"https://huggingface.co/{REPO}/resolve/main/onnx/vision_model_q4f16.onnx", headers=AGENT, timeout=600)
    r.raise_for_status()
    f.write_bytes(r.content)
    net = ort.InferenceSession(str(f), providers=["CPUExecutionProvider"])
    feed = net.get_inputs()[0].name
    look = set((Path(__file__).parent / "look.txt").read_text().split())
    rows = [(t.parent, x) for t in sorted(images.rglob("*.csv")) for x in csv.DictReader(t.open(encoding="utf-8"))]
    rows = sorted(rows, key=lambda x: (x[1]["source"], x[1]["file"]))[part::parts]
    ids, pool, mean = [], [], []
    (out / "look").mkdir(parents=True, exist_ok=True)
    for n, (d, q) in enumerate(rows):
        im, key = Image.open(d / q["file"]).convert("RGB"), q["source"] + "/" + q["file"]
        rnd = random.Random(key)
        p, v = net.run(["last_hidden_state", "pooler_output"], {feed: np.stack([ready(im), ready(crop(im, rnd)), ready(crop(im, rnd))])})
        ids.append(key)
        pool.append(unit(v.astype("float32")).astype("float16"))
        mean.append(unit(p.astype("float32")).mean(1).astype("float16"))
        if q["source"] == "commons" and q["file"] in look:
            name = q["file"].replace("/", "_")[:-4]
            np.save(out / "look" / f"{name}.npy", unit(p[0].astype("float32")).astype("float16"))
            im.thumbnail((640, 640))
            im.save(out / "look" / f"{name}.jpg", quality=84)
        if n % 200 == 0:
            print(n, "of", len(rows), flush=True)
    np.savez(out / f"views_{part}.npz", ids=np.array(ids), pool=np.stack(pool), mean=np.stack(mean))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
