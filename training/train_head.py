"""Teach the photo check, test it, and write web/photo/head.json and head.bin.

Usage: train_head.py DATA WEB [OLD_HEAD_JSON]
DATA holds what train.yml and views.yml made: photos.csv, clip32_0.npy,
siglip_0.npy, siglip2_0.npy and views_*.npz. About five minutes on two cores."""
import datetime
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
import torch
from common import CLASSES
from joblib import Parallel, delayed
from scipy.optimize import minimize_scalar
from scipy.sparse.csgraph import connected_components
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from torch import nn

SURE, HIDDEN, NETS, WIDTH = 0.7, 256, 2, 768
N = len(CLASSES)
ORDINARY = CLASSES.index("ordinary")


def weigh(y, source, power=.6):
    c = np.bincount(y, minlength=N)
    w = ((c.sum() / N / np.maximum(c, 1)) ** power)[y]
    w[source == "concrete"] *= .3           # 1,400 near-identical close-ups
    w[source == "commons"] *= 1.5
    return torch.tensor(w, dtype=torch.float32)


def teach(x, y, w, seed, epochs=24):
    """One hidden layer. Each photo is seen half the time whole, half the time cropped or mirrored."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    x, n = torch.tensor(x), len(y)
    t = nn.functional.one_hot(torch.tensor(y), N).float() * .95 + .05 / N
    net = nn.Sequential(nn.Dropout(.2), nn.Linear(WIDTH, HIDDEN), nn.ReLU(), nn.Dropout(.5), nn.Linear(HIDDEN, N))
    o = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=.05)
    rate = torch.optim.lr_scheduler.OneCycleLR(o, 2e-3, total_steps=epochs * (n // 256 + 1))
    for _ in range(epochs):
        now = x[torch.arange(n), torch.where(torch.rand(n) < .5, 0, torch.randint(1, 3, (n,)))]
        order = torch.randperm(n)
        for i in range(0, n, 256):
            a = order[i:i + 256]
            b, k = a[torch.randperm(len(a))], float(rng.beta(.3, .3))
            out = torch.log_softmax(net(k * now[a] + (1 - k) * now[b]), 1)
            loss = -(out * (k * t[a] + (1 - k) * t[b])).sum(1).mul(k * w[a] + (1 - k) * w[b]).mean()
            o.zero_grad()
            loss.backward()
            o.step()
            rate.step()
    return net.eval()


def teach_parts(x, y, w, epochs=25):
    """A single layer on the average of the 196 picture parts. Applied to one part, it says what that part looks like."""
    torch.manual_seed(0)
    x, t, n = torch.tensor(x), torch.tensor(y), len(y)
    net = nn.Linear(WIDTH, N)
    o = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=.01)
    for _ in range(epochs):
        order, view = torch.randperm(n), torch.randint(0, 3, (n,))
        for i in range(0, n, 256):
            a = order[i:i + 256]
            loss = (nn.functional.cross_entropy(net(x[a, view[a]]), t[a], reduction="none", label_smoothing=.05) * w[a]).mean()
            o.zero_grad()
            loss.backward()
            o.step()
    return net


def ask(nets, x, calm=1.):
    with torch.no_grad():
        return sum(torch.softmax(m(torch.tensor(x)) / calm, 1).numpy() for m in nets) / len(nets)


def score(p, y):
    a, sure = p.argmax(1), p.max(1) >= SURE
    ok, plain = a == y, y == ORDINARY
    part = lambda v: round(float(v.mean()), 3) if len(v) else None
    return {"photos": len(y), "answered": part(sure), "right": part(ok[sure]), "false_alarms": part((sure & (a != ORDINARY))[plain]), "missed": part((sure & (a == ORDINARY))[~plain]),
            "found": {CLASSES[c]: [int((sure & ok)[y == c].sum()), int((y == c).sum())] for c in range(N) if c != ORDINARY and (y == c).any()}}


def main(data: Path, web: Path, old: Path | None):
    df = pd.read_csv(data / "photos.csv", keep_default_na=False)
    source, file = df.source.to_numpy(), df.file.to_numpy()
    commons = source == "commons"
    y = df.label.replace({"concrete1": "crack", "concrete0": "ordinary"}).map(CLASSES.index).to_numpy().copy()
    vec = {k: np.load(data / f"{k}_0.npy").astype("float32") for k in ("clip32", "siglip", "siglip2")}
    every = np.concatenate(list(vec.values()), 1) / 3 ** .5

    # near-identical Commons photos count as one group and never sit on both sides of a test
    c = np.where(commons)[0]
    group = (df.source + "/" + df.group).to_numpy().astype(object)
    group[c] = ["same%d" % g for g in connected_components(sp.csr_matrix(every[c] @ every[c].T > .9))[1]]

    # photos checked by eye: a test that is never trained on, and corrected crack labels
    seen = json.loads((Path(__file__).parent / "checked.json").read_text())
    place = {f: i for i, f in enumerate(file) if commons[i]}
    hand = np.array([place[f] for f in seen["test"]])
    hand_y = np.array([CLASSES.index(v) for v in seen["test"].values()])
    fixed = np.zeros(len(df), bool)
    official = ((source == "medic") & (df.split == "test")).to_numpy()

    # how well three different picture models agree with each label, from models that never saw that photo
    free = np.where(~official)[0]

    def outside(k):
        p = np.zeros((len(df), N))
        for a, b in GroupKFold(5).split(free, groups=group[free]):
            a, b = free[a], free[b]
            p[b] = LogisticRegression(C=20, max_iter=400).fit(vec[k][a], y[a], sample_weight=weigh(y[a], source[a], .7).numpy()).predict_proba(vec[k][b])
        return p
    agree = (sum(Parallel(2)(delayed(outside)(k) for k in vec)) / 3)[np.arange(len(df)), y]
    first = y.copy()
    for f, v in seen["fixed"].items():
        y[place[f]] = CLASSES.index(v)
        fixed[place[f]] = True

    keep = ~official & ~np.isin(group, list(set(group[hand]))) & ((every @ every[hand].T).max(1) < .93)
    loose = commons & ~fixed
    keep &= ~(loose & (first == CLASSES.index("crack")))
    keep &= ~(loose & (first < CLASSES.index("crack")) & (agree < .35))     # in a disaster category, but the photo shows something else
    keep &= ~(loose & (first == ORDINARY) & (agree < .03))

    look = {k: np.zeros((len(df), 3, WIDTH), "float32") for k in ("pool", "mean")}
    row = {k: i for i, k in enumerate(df.id)}
    for f in data.rglob("views_*.npz"):
        z = np.load(f)
        at = [row[i] for i in z["ids"]]
        for k in look:
            look[k][at] = z[k] * WIDTH ** .5
    x, part = look["pool"], look["mean"]

    # one part in six stays out to set how far the percentages can be trusted
    rng = np.random.default_rng(0)
    some = np.unique(group[keep & commons])
    out = keep & (((source == "medic") & (df.split == "dev").to_numpy()) | np.isin(group, rng.choice(some, len(some) // 6, replace=False))
                  | np.isin(group, ["walls/walls0", "walls/walls5", "walls/walls9"]))
    learn = keep & ~out
    trial = [teach(x[learn], y[learn], weigh(y[learn], source[learn]), s) for s in range(NETS)]
    loss = lambda t: -np.log(ask(trial, x[out, 0], t)[np.arange(out.sum()), y[out]] + 1e-9).mean()
    calm = round(float(minimize_scalar(loss, bounds=(.4, 2), method="bounded").x), 4)
    walls = out & (source == "walls")

    nets = [teach(x[keep], y[keep], weigh(y[keep], source[keep]), s) for s in range(NETS)]
    parts = teach_parts(part[keep], y[keep], weigh(y[keep], source[keep]))
    tests = {"official": score(ask(nets, x[official, 0], calm), y[official]), "by_eye": score(ask(nets, x[hand, 0], calm), hand_y),
             "wall_cracks": score(ask(trial, x[walls, 0], calm), y[walls])}
    if old:
        h = json.loads(old.read_text())
        w, b, k = np.array(h["weights"]), np.array(h["bias"]), [CLASSES.index(n) for n in h["classes"]]
        both = official & np.isin(y, k)
        z = vec["clip32"][both] @ w.T + b
        p = np.zeros((both.sum(), N))
        p[:, k] = np.exp(z - z.max(1, keepdims=True)) / np.exp(z - z.max(1, keepdims=True)).sum(1, keepdims=True)
        tests["old_check_on_its_four_kinds"] = score(p, y[both])
        tests["new_check_on_the_same_photos"] = score(ask(nets, x[both, 0], calm), y[both])
    print(json.dumps(tests, indent=1))

    count = {n: int((y[keep] == i).sum()) for i, n in enumerate(CLASSES)}
    t = tests["official"]
    of100 = lambda v: f"{round(v * 100)} of 100"
    wall, mixed = tests["wall_cracks"]["found"]["crack"], tests["by_eye"]["found"]["crack"]
    words = {
        "result": f"On {t['photos']:,} test photos picked by researchers and never used for training, it answered for {of100(t['answered'])}, and {of100(t['right'])} of those answers were right. "
                  f"It called {of100(t['false_alarms'])} ordinary photos a disaster, and passed {of100(t['missed'])} disasters as ordinary. Cracks were tested apart: it recognised {wall[0]} of {wall[1]} phone photos of cracked walls, but only {mixed[0]} of {mixed[1]} mixed photos of cracks in roads, rock and old plaster",
        "training": f"It learned from {keep.sum():,} photos: {count['landslide']:,} of landslides, {count['flood']:,} of floods, {count['fire']:,} of fires, {count['damage']:,} of damaged buildings and roads, "
                    f"{count['crack']:,} of cracks and {count['ordinary']:,} of ordinary places. On {t['photos']:,} other photos, {of100(t['right'])} of its answers were right. For about {round(100 - t['answered'] * 100)} of 100 it says it can't tell. "
                    f"It mistakes about {of100(t['false_alarms'])} ordinary photos for a disaster. It's good at cracks in walls and weak at cracks in roads, rock and old plaster."}
    head = {"made": f"{datetime.date.today()}", "model": "onnx-community/siglip2-base-patch16-224-ONNX, q4f16", "classes": CLASSES, "sure": SURE, "hidden": HIDDEN, "nets": NETS, "calm": calm,
            "parts": [], "photos": count, "tests": tests, "test": words}
    s = [m.state_dict() for m in nets]
    blocks = {"w1": [d["1.weight"] for d in s], "b1": [d["1.bias"] for d in s], "w2": [d["4.weight"] for d in s], "b2": [d["4.bias"] for d in s], "wp": [parts.weight.detach()]}
    raw = b""
    for name, v in blocks.items():
        v = np.concatenate([q.numpy().ravel() for q in v]).astype("<f4")
        head["parts"].append([name, len(v)])
        raw += v.tobytes()
    (web / "photo").mkdir(parents=True, exist_ok=True)
    (web / "photo" / "head.bin").write_bytes(raw)
    (web / "photo" / "head.json").write_text(json.dumps(head, indent=1, allow_nan=False) + "\n")
    # a few vectors with their answers, so that the browser's copy of this sum can be checked
    i = hand[::90]
    (Path(__file__).parents[1] / "tests" / "photo_check.json").write_text(json.dumps({"x": np.round(vec["siglip2"][i], 5).tolist(), "p": np.round(ask(nets, x[i, 0], calm), 4).tolist()}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
