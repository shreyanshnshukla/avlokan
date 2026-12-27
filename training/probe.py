import re, time, json, sys
import numpy as np, requests
S = requests.Session(); S.headers["User-Agent"] = "Avlokan/1.0 (student project; +https://github.com/shreyanshnshukla/avlokan)"
out = {}
def safe(name, f):
    try: out[name] = f()
    except Exception as e: out[name] = repr(e)[:300]
    print(name, str(out[name])[:1500], flush=True)
def medic():
    h = S.get("https://crisisnlp.qcri.org/medic/index.html", timeout=60).text
    links = sorted(set(re.findall(r'href="([^"]+)"', h)))
    links = [l for l in links if re.search(r"gz|zip|tar|terms|medic", l, re.I)]
    r = {}
    for l in links:
        u = requests.compat.urljoin("https://crisisnlp.qcri.org/medic/index.html", l)
        try:
            q = S.get(u, stream=True, timeout=60); r[u] = [q.status_code, q.headers.get("content-length"), q.headers.get("content-type"), q.headers.get("accept-ranges")]
            if "terms" in u: r[u].append(re.sub(r"<[^>]+>|\s+", " ", q.text)[:3500])
            q.close()
        except Exception as e: r[u] = repr(e)[:100]
    return r
def mendeley():
    j = S.get("https://data.mendeley.com/public-api/datasets/hxrry6krs7", timeout=60); r = [j.status_code, j.text[:600]]
    f = S.get("https://data.mendeley.com/public-api/datasets/hxrry6krs7/files?folder_id=root&version=1", timeout=60); return r + [f.status_code, f.text[:1500]]
def models():
    r = {}
    for m in ["Xenova/clip-vit-base-patch32", "Xenova/siglip-base-patch16-224", "onnx-community/siglip2-base-patch16-224-ONNX", "onnx-community/dinov2-small-ONNX", "onnx-community/dinov2-with-registers-small-ONNX", "onnx-community/dinov2-with-registers-base-ONNX","onnx-community/dinov3-vits16-pretrain-lvd1689m-ONNX"]:
        try: r[m] = [f"{x['path'][5:]} {x['size']/1e6:.0f}" for x in S.get(f"https://huggingface.co/api/models/{m}/tree/main/onnx", timeout=60).json() if re.search(r"(vision_)?model_(q4f16|quantized|fp16|uint8)\.onnx$|/model\.onnx$|/vision_model\.onnx$", x["path"]) and "text" not in x["path"]]
        except Exception as e: r[m] = repr(e)[:200]
    return r
def speed():
    import onnxruntime as ort
    r = {}
    for m, f in [("Xenova/clip-vit-base-patch32", "vision_model_q4f16"), ("Xenova/siglip-base-patch16-224", "vision_model_q4f16"), ("onnx-community/siglip2-base-patch16-224-ONNX", "vision_model_q4f16"), ("onnx-community/siglip2-base-patch16-224-ONNX", "vision_model"), ("onnx-community/siglip2-base-patch16-224-ONNX", "vision_model_quantized")]:
        try:
            p = f"/tmp/{f}.onnx"; open(p, "wb").write(S.get(f"https://huggingface.co/{m}/resolve/main/onnx/{f}.onnx", timeout=600).content)
            s = ort.InferenceSession(p, providers=["CPUExecutionProvider"]); x = np.random.randn(8, 3, 224, 224).astype("float32"); s.run(None, {s.get_inputs()[0].name: x}); t = time.time(); o = s.run(None, {s.get_inputs()[0].name: x})
            r[m + " " + f] = [round(8 / (time.time() - t), 1), [(a.name, b.shape) for a, b in zip(s.get_outputs(), o)]]
        except Exception as e: r[m + " " + f] = repr(e)[:300]
    return r
safe("medic", medic); safe("mendeley", mendeley); safe("models", models); safe("speed", speed)
import shutil, os; out["disk"] = [shutil.disk_usage("/").free / 1e9, os.cpu_count()]
json.dump(out, open(sys.argv[1], "w"), indent=1)
