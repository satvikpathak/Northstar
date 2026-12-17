"""Round 2, VALIDATION only: fine-tuned bge-small (Model A candidate) alone and blended with the shipped
wide & deep model. Reads no test data.

Usage (in projectpilot-train:dev, repo at /work, data at /data):
    python training/finetune_blend_check.py research_area_finetune/<run>
"""

import json
import sys

import numpy as np

sys.path.insert(0, "/work/training")
from common import best_global_threshold, load_split, sigmoid  # noqa: E402

codes = [x["code"] for x in json.loads(open("/data/processed/arxiv/labels.json").read())]
_, _, y = load_split("/data/processed/arxiv", "/data/emb/arxiv", "val", codes)
y = y.astype(bool)
ft = sigmoid(np.load(f"/work/training/runs/{sys.argv[1]}/val_logits.npy"))
wd = sigmoid(np.load("/work/training/runs/research_area/20261216T173124Z/val_logits.npy"))
assert ft.shape == wd.shape == y.shape, (ft.shape, wd.shape, y.shape)
out = {}


def report(name, p):
    top = np.argsort(-p, axis=1)[:, :3]
    p1 = float(y[np.arange(len(y)), top[:, 0]].mean())
    p3 = float(np.take_along_axis(y, top, 1).mean())
    thr, f1 = best_global_threshold(y, p)
    out[name] = {"p_at_1": round(p1, 4), "p_at_3": round(p3, 4), "micro_f1": round(float(f1), 4)}
    out[name]["threshold"] = thr
    print(f"{name:<44} P@1 {p1:.4f}  P@3 {p3:.4f}  micro-F1 {f1:.4f} (thr {thr})", flush=True)


report("shipped wide&deep (c)", wd)
report("fine-tuned bge-small", ft)
for w in (0.25, 0.5, 0.75):
    report(f"blend (1-{w}) wide&deep + {w} fine-tuned", (1 - w) * wd + w * ft)
print("JSON " + json.dumps(out))
