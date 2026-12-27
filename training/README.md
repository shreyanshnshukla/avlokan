# How the photo check was taught

The check runs in the visitor's browser. [SigLIP 2](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX), an image model by Google, turns a photo into 768 numbers, and a small network from this folder turns those into landslide, flood, fire, damage, crack or ordinary. A second, single layer looks at the 196 parts of the photo one by one and says which of them look like the answer.

## Steps

| Step | Where | What it does |
|---|---|---|
| `get_medic.py`, `get_cracks.py`, `get_commons.py` | GitHub Actions, `train.yml` | Downloads about 33,000 photos |
| `embed.py`, `pack.py` | GitHub Actions, `train.yml` | Turns them into numbers with three image models |
| `views.py` | GitHub Actions, `views.yml` | Does it again for cropped and mirrored copies |
| `checked.json` | By eye | 586 test photos that show what their label says, and 149 corrected labels |
| `train_head.py` | Any laptop, a few minutes | Drops wrong labels, trains, tests, and writes `web/photo/head.json` and `head.bin` |

Both workflows are in this folder. They ran on the branch `train`; copy them to `.github/workflows/` to run them again.

## Results

The full table is in [`web/photo/head.json`](../web/photo/head.json) under `tests`. The first check, of 27 December 2026, used CLIP and 2,066 photos. On the 2,431 official test photos of the four kinds both checks know:

| | First check | This one |
|---|---|---|
| Gives an answer | 87% | 89% |
| Answers that are right | 87% | 95% |
| Ordinary photos called a disaster | 14% | 3% |

It is weak on cracks outside walls: roads, rock and old plaster.

## Photos and licences

- [MEDIC](https://crisisnlp.qcri.org/medic/), Alam, Alam, Hasan, Hasnat, Imran and Ofli (2022), Qatar Computing Research Institute, CC BY-NC-SA 4.0. **Non-commercial: the trained files `head.json` and `head.bin` carry the same limit.** Its official test photos were never used for training.
- [Wall cracks photographed with phones](https://data.mendeley.com/datasets/hxrry6krs7), CC BY 4.0.
- [Concrete crack images](https://data.mendeley.com/datasets/5y9wdsg2zt), Özgenel, CC BY 4.0.
- Wikimedia Commons, many authors. The six sample photos on the page name their authors in `web/photo/samples.json`.
