"""Turn photos into numbers with exactly the model file that visitors' browsers
use. Usage: embed.py IMAGES OUT model part parts"""
import csv
import sys
from pathlib import Path

import numpy as np
import requests
from common import AGENT
from PIL import Image

MODELS = {"clip32": ("Xenova/clip-vit-base-patch32", "crop", (0.48145466, 0.4578275, 0.40821073), (0.26862954, 0.26130258, 0.27577711), "image_embeds"),
          "siglip": ("Xenova/siglip-base-patch16-224", "squash", (0.5,) * 3, (0.5,) * 3, "pooler_output"),
          "siglip2": ("onnx-community/siglip2-base-patch16-224-ONNX", "squash", (0.5,) * 3, (0.5,) * 3, "pooler_output")}


def prepare(f, how, mean, std):
    im = Image.open(f).convert("RGB")
    if how == "crop":
        k = 224 / min(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.BICUBIC)
        x, y = (im.width - 224) // 2, (im.height - 224) // 2
        im = im.crop((x, y, x + 224, y + 224))
    else:
        im = im.resize((224, 224), Image.BICUBIC if how == "cubic" else Image.BILINEAR)
    return ((np.asarray(im, "float32") / 255 - mean) / std).transpose(2, 0, 1).astype("float32")


def main(images: Path, out: Path, name: str, part: int, parts: int):
    import onnxruntime as ort

    repo, how, mean, std, want = MODELS[name]
    f = Path("/tmp") / f"{name}.onnx"
    r = requests.get(f"https://huggingface.co/{repo}/resolve/main/onnx/vision_model_q4f16.onnx", headers=AGENT, timeout=600)
    r.raise_for_status()
    f.write_bytes(r.content)
    net = ort.InferenceSession(str(f), providers=["CPUExecutionProvider"])
    feed, rows = net.get_inputs()[0].name, []
    for t in sorted(images.rglob("*.csv")):
        rows += [(t.parent, x) for x in csv.DictReader(t.open(encoding="utf-8"))]
    rows = sorted(rows, key=lambda x: (x[1]["source"], x[1]["file"]))[part::parts]
    ids, vec = [], []
    for i in range(0, len(rows), 8):
        some = rows[i:i + 8]
        x = np.stack([prepare(d / q["file"], how, mean, std) for d, q in some])
        v = net.run([want], {feed: x})[0].astype("float32")
        vec.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        ids += [q["source"] + "/" + q["file"] for _, q in some]
        if i % 400 == 0:
            print(i, "of", len(rows), flush=True)
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out / f"{name}_{part}.npz", ids=np.array(ids), v=np.concatenate(vec).astype("float16"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
