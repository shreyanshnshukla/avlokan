"""The public site builds whole, and says nothing it shouldn't."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    (out / "data").mkdir()
    (out / "data" / "today.json").write_text("{}")
    (out / "old.html").write_text("from an earlier build")
    build_site.build(out)
    return out


def test_every_link_leads_somewhere(site):
    for page in site.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        ids = set(re.findall(r'\bid="([^"]+)"', text))
        for to in re.findall(r'(?:href|src)="([^"]+)"', text):
            if to.startswith(("http", "tel:", "#")):
                assert not to.startswith("#") or to[1:] in ids, (page.name, to)
            else:
                assert (site / to.split("?")[0].split("#")[0]).exists(), (page.name, to)
    for js in (site / "js").glob("*.js"):
        for to in re.findall(r'from "([^"]+)"', js.read_text(encoding="utf-8")):
            assert (js.parent / to.split("?")[0]).exists(), (js.name, to)


def test_a_new_build_replaces_pages_and_keeps_the_day(site):
    assert not (site / "old.html").exists() and (site / "data" / "today.json").exists() and (site / ".nojekyll").exists()
    assert "VERSION" not in (site / "sw.js").read_text() and not any("PHOTO_" in p.read_text(encoding="utf-8") for p in site.glob("*.html"))


def test_hindi_says_as_much_as_english(site):
    text = (site / "ready.html").read_text(encoding="utf-8")
    for panel in re.findall(r'<div class="hazard".*?</div></div></div>\s*</div>', text, re.S):
        en, hi = (re.search(rf'<div lang="{k}">(.*?)</div></div></div>', panel, re.S).group(1) for k in ("en", "hi"))
        assert en.count("<li>") == hi.count("<li>") > 10 and en.count("<h3>") == hi.count("<h3>") == 4


def test_only_published_disasters_are_in_3d(site):
    for about in site.glob("3d/*/about.json"):
        a = json.loads(about.read_text())
        assert a["source"].startswith("https://") and re.search(r"20\d\d", a["event"])
        assert (about.parent / "height.bin").stat().st_size == 2 * a["mesh"] ** 2


def test_nothing_private_is_published(site):
    text = " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in site.rglob("*") if p.suffix in (".html", ".js", ".json", ".css") and p.name != "three.js")
    assert "/api/" not in text.replace("/api/events", "") and not re.search(r"[\w.]+@[\w.]+\.(?:in|com)", text)


def test_the_photo_classifier_is_whole():
    h = json.loads((ROOT / "web" / "photo" / "head.json").read_text())
    c, n, size = len(h["classes"]), h["nets"], dict(h["parts"])
    assert size == {"w1": n * h["hidden"] * 768, "b1": n * h["hidden"], "w2": n * c * h["hidden"], "b2": n * c, "wp": c * 768}
    assert (ROOT / "web" / "photo" / "head.bin").stat().st_size == 4 * sum(size.values()) and 0.5 < h["sure"] < 0.95
    assert h["tests"]["official"]["right"] > 0.93 and h["tests"]["official"]["false_alarms"] < 0.05
    js = (ROOT / "web" / "js" / "photo.js").read_text()
    assert all(f"  {k}: {{ name:" in js for k in h["classes"])
    samples = json.loads((ROOT / "web" / "photo" / "samples.json").read_text())
    assert len(samples) == 6 and all((ROOT / "web" / "photo" / x["file"]).exists() and x["author"] and x["licence"].startswith("CC") for x in samples)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_browser_gets_the_same_answers_as_the_training(tmp_path):
    """photo.js does the last step of the check in plain JavaScript. It has to match the network that was trained."""
    js = (ROOT / "web" / "js" / "photo.js").read_text()
    part = js[js.index("// head.bin holds"):js.index("function load(tell)")] + js[js.index("const softmax"):js.index("// How strongly")]
    (tmp_path / "t.mjs").write_text(part.replace("export ", "") + """
import { readFileSync as r } from "node:fs";
const [web, check] = process.argv.slice(2), b = r(web + "/head.bin"), head = readHead(JSON.parse(r(web + "/head.json")), b.buffer.slice(b.byteOffset, b.byteOffset + b.length));
let worst = 0; const t = JSON.parse(r(check));
t.x.forEach((v, n) => classify(v, head).forEach((a) => { worst = Math.max(worst, Math.abs(a.p - t.p[n][head.classes.indexOf(a.name)])); }));
console.log(t.x.length, worst);""")
    out = subprocess.run(["node", str(tmp_path / "t.mjs"), str(ROOT / "web" / "photo"), str(ROOT / "tests" / "photo_check.json")], capture_output=True, text=True, check=True).stdout.split()
    assert int(out[0]) >= 5 and float(out[1]) < 0.002
