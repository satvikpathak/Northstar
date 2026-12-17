"""Memory check: the API with both current trained models PLUS an int8 ONNX fine-tuned encoder for Model A.

Run in the production API image with the exported folder mounted at /ft (model.onnx + tokenizer.json):
    docker run --rm -e PYTHONPATH=. -v <export>:/ft:ro -v <this file>:/m.py:ro \
        projectpilot-api:better-prod python /m.py
"""

import json
import sys


def mib(field):
    for line in open("/proc/self/status"):
        if line.startswith(field + ":"):
            return round(int(line.split()[1]) / 1024, 1)


out = {}
import app.main  # noqa: E402,F401
from app.trained_models.service import get_trained_models  # noqa: E402

models = get_trained_models()
text = (
    "Crop disease detection from leaf images with a phone app for farmers, using plant disease datasets. " * 4
)
for name in ("research_area", "task_types"):
    models.classify(name, text, 5)
out["current_models_after_first_predictions"] = mib("VmRSS")
drop_wide = "--drop-wide" in sys.argv
if drop_wide:  # what removing Model A's wide part would give back (its int8 pages were never all read here)
    models.heads["research_area"].words = None

import numpy as np  # noqa: E402
import onnxruntime as ort  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

opts = ort.SessionOptions()
opts.intra_op_num_threads = 1
opts.enable_cpu_mem_arena = False  # no big reusable buffer: smaller peak, slightly slower
session = ort.InferenceSession("/ft/model.onnx", opts, providers=["CPUExecutionProvider"])
tok = Tokenizer.from_file("/ft/tokenizer.json")
tok.enable_truncation(256)
out["after_loading_finetuned_session"] = mib("VmRSS")
for i in range(50):
    enc = tok.encode(text + f" variant {i}")
    ids = np.array([enc.ids], dtype=np.int64)
    mask = np.array([enc.attention_mask], dtype=np.int64)
    session.run(None, {"input_ids": ids, "attention_mask": mask})
    for name in ("research_area", "task_types"):
        models.classify(name, text + f" {i}", 5)
out["after_50_predictions_all_three"] = mib("VmRSS")
out["peak_VmHWM"] = mib("VmHWM")
print(json.dumps(out))
for head in models.heads.values():  # worst case: every page of the memory-mapped word weights read once
    if getattr(head, "wide_q", None) is not None:
        int(head.wide_q.sum(dtype="int64"))
print(json.dumps({"after_touching_all_word_weights": mib("VmRSS"), "peak_VmHWM": mib("VmHWM")}))
