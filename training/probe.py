import json, sys, requests
S = requests.Session(); S.headers["User-Agent"] = "Avlokan/1.0 (student project; +https://github.com/shreyanshnshukla/avlokan)"
out = {}
def g(name, u, f=lambda r: r.text[:2500], **k):
    try: r = S.get(u, timeout=60, **k); out[name] = [r.status_code, f(r) if r.ok else r.text[:200]]
    except Exception as e: out[name] = repr(e)[:200]
g("figshare", "https://api.figshare.com/v2/articles/27852075", lambda r: {k: r.json().get(k) for k in ("title", "license", "files", "has_linked_file")})
for q in ("medic disaster", "MEDIC", "disaster image", "landslide", "crisismmd", "incidents1m", "flood image", "wildfire", "earthquake damage", "wall crack", "crack", "disaster classification", "aider", "comprehensive disaster dataset"):
    g("hf " + q, "https://huggingface.co/api/datasets", lambda r: [[d["id"], d.get("downloads"), [t for t in d.get("tags", []) if t.startswith(("license", "size", "modality"))]] for d in r.json()], params={"search": q, "limit": 25, "sort": "downloads", "direction": -1})
g("crack folders", "https://data.mendeley.com/public-api/datasets/hxrry6krs7/folders/1")
g("crack zip", "https://data.mendeley.com/public-api/zip/hxrry6krs7/download/1", lambda r: [r.headers.get("content-length"), r.headers.get("content-type"), r.url], stream=True)
g("cmmd readme", "https://huggingface.co/datasets/QCRI/CrisisMMD/tree/main")
g("cmmd damage", "https://huggingface.co/datasets/QCRI/CrisisMMD/resolve/main/damage/test.json", lambda r: r.text[:600])
g("openverse", "https://api.openverse.org/v1/images/", lambda r: [r.json().get("result_count"), [[x["title"], x["url"], x["license"]] for x in r.json()["results"][:4]]], params={"q": "landslide road", "license_type": "all-cc", "page_size": 20})
g("wayback", "https://web.archive.org/cdx/search/cdx?url=crisisnlp.qcri.org/data/medic/*&output=json&limit=20")
json.dump(out, open(sys.argv[1], "w"), indent=0)
