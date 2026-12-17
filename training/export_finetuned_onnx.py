"""Export a fine-tuned encoder classifier (training/finetune_encoder.py) to ONNX and quantise it to int8.

The server cannot run PyTorch (too big for the 512 MB host), so the whole network (encoder + output layer) is
written as one ONNX graph: input_ids, attention_mask -> 146 logits. Dynamic int8 quantisation then stores the
weight matrices as 8-bit integers (about 4x smaller) and onnxruntime computes with them directly.

Outputs in --out: model_fp32.onnx (kept out of git), model.onnx (int8, served), tokenizer.json, export.json
(sizes, sha256, and the largest logit difference fp32 vs int8 on a few validation texts).

Example:
    python training/export_finetuned_onnx.py --run-dir training/runs/research_area_finetune/<ts> \
        --out /data/ft_export/research_area
    (--run-dir omitted: exports the untrained base encoder with a random output layer, for memory tests only)
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from common import sha256_file
from finetune_encoder import FineTunedClassifier


def main() -> None:
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModel, AutoTokenizer

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path, default=None)
    ap.add_argument("--model-dir", default="/data/hf/bge-small-en-v1.5")
    ap.add_argument("--data", type=Path, default=Path("/data/processed/arxiv"))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    num_labels = len(json.loads((args.data / "labels.json").read_text()))
    model = FineTunedClassifier(AutoModel.from_pretrained(args.model_dir), num_labels, dropout=0.0)
    if args.run_dir is not None:
        from safetensors.torch import load_file

        model.load_state_dict(load_file(str(args.run_dir / "model.safetensors")))
    model.eval()
    tokenizer = AutoTokenizer.from_pretrained(args.run_dir / "tokenizer" if args.run_dir else args.model_dir)

    texts = pd.read_parquet(args.data / "val.parquet", columns=["text"]).text.tolist()[:16]
    enc = tokenizer(texts, truncation=True, max_length=256, padding=True, return_tensors="pt")
    fp32 = args.out / "model_fp32.onnx"
    torch.onnx.export(
        model,
        (enc["input_ids"], enc["attention_mask"]),
        str(fp32),
        input_names=["input_ids", "attention_mask"],
        output_names=["logits"],
        dynamic_axes={"input_ids": {0: "batch", 1: "tokens"}, "attention_mask": {0: "batch", 1: "tokens"}},
        opset_version=17,
        dynamo=False,
    )
    int8 = args.out / "model.onnx"
    quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8)
    shutil.copyfile(Path(tokenizer.name_or_path) / "tokenizer.json", args.out / "tokenizer.json")

    with torch.no_grad():
        ref = model(enc["input_ids"], enc["attention_mask"]).numpy()
    feed = {"input_ids": enc["input_ids"].numpy(), "attention_mask": enc["attention_mask"].numpy()}
    got = {}
    for name, path in (("fp32", fp32), ("int8", int8)):
        got[name] = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"]).run(None, feed)[0]
    report = {
        "run_dir": None if args.run_dir is None else args.run_dir.as_posix(),
        "files": {p.name: {"bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in (int8, fp32)},
        "max_abs_logit_diff_fp32_onnx_vs_torch": float(np.abs(got["fp32"] - ref).max()),
        "max_abs_logit_diff_int8_vs_torch": float(np.abs(got["int8"] - ref).max()),
        "top1_agreement_int8_vs_torch_16_texts": float((got["int8"].argmax(1) == ref.argmax(1)).mean()),
    }
    (args.out / "export.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
