"""Shared by the steps that teach the photo check. See training/README.md."""
from __future__ import annotations

import csv
import io
from pathlib import Path

AGENT = {"User-Agent": "Avlokan/1.0 (student project; https://github.com/shreyanshnshukla/avlokan)"}
CLASSES = ["landslide", "flood", "fire", "damage", "crack", "ordinary"]
SIDE = 448
FIELDS = ["file", "source", "label", "group", "split", "title", "url"]


def shrink(data, to: Path, side: int = SIDE) -> bool:
    """Save a small copy; False when the bytes aren't a usable photo."""
    from PIL import Image, ImageOps

    try:
        im = Image.open(io.BytesIO(data) if isinstance(data, bytes) else data)
        if im.format == "JPEG":
            im.draft("RGB", (side * 2, side * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        if min(im.size) < 100 or max(im.size) > 6 * min(im.size):
            return False
        im.thumbnail((side, side), Image.BICUBIC)
        to.parent.mkdir(parents=True, exist_ok=True)
        im.save(to, "JPEG", quality=92)
        return True
    except Exception:
        return False


def write_rows(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
