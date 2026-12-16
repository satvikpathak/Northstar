"""Trained-model inference, endpoints and the classify_project tool, with tiny made-up weights.

The real weights are never used here: each test writes a 6-input head with random weights to a temp folder
and checks the numpy forward pass against an independent straightforward implementation.
"""

import asyncio
import json
import math
import struct

import numpy as np
import pytest

from app.agents.tools import registry
from app.agents.tools.registry import ToolContext, ToolError
from app.trained_models.head import TrainedHead, load_safetensors
from app.trained_models.service import TrainedModels, set_trained_models
from app.trained_models.tfidf import TfidfWords, save_hashed_vocabulary

DIM = 6


def write_safetensors(path, tensors: dict[str, np.ndarray]) -> None:
    header, offset, blobs = {}, 0, []
    for name, array in tensors.items():
        raw = np.ascontiguousarray(array, dtype=np.float32).tobytes()
        header[name] = {
            "dtype": "F32",
            "shape": list(array.shape),
            "data_offsets": [offset, offset + len(raw)],
        }
        offset += len(raw)
        blobs.append(raw)
    head = json.dumps(header).encode()
    path.write_bytes(struct.pack("<Q", len(head)) + head + b"".join(blobs))


def make_head(folder, labels, hidden=(4,), seed=0, threshold=0.5, temperature=1.0):
    rng = np.random.default_rng(seed)
    tensors, size_in = {}, DIM
    for block, size_out in enumerate(hidden):
        tensors[f"layers.{4 * block}.weight"] = rng.normal(size=(size_out, size_in))
        tensors[f"layers.{4 * block}.bias"] = rng.normal(size=size_out)
        tensors[f"layers.{4 * block + 1}.weight"] = rng.normal(1, 0.1, size=size_out)
        tensors[f"layers.{4 * block + 1}.bias"] = rng.normal(0, 0.1, size=size_out)
        size_in = size_out
    last = 4 * len(hidden)
    tensors[f"layers.{last}.weight"] = rng.normal(size=(len(labels), size_in))
    tensors[f"layers.{last}.bias"] = rng.normal(size=len(labels))
    folder.mkdir(parents=True)
    write_safetensors(folder / "model.safetensors", tensors)
    (folder / "head.json").write_text(
        json.dumps(
            {
                "labels": [{"code": c, "name": c.upper()} for c in labels],
                "hidden_sizes": list(hidden),
                "threshold": threshold,
                "temperature": temperature,
                "run_dir": "training/runs/x/1",
            }
        )
    )
    return {k: v.astype(np.float32) for k, v in tensors.items()}


def reference_probs(tensors, hidden, x, temperature):
    """Plain loops, written independently of app.trained_models.head."""
    out = []
    for row in x:
        h = list(row)
        for block in range(len(hidden)):
            w, b = tensors[f"layers.{4 * block}.weight"], tensors[f"layers.{4 * block}.bias"]
            h = [sum(w[j][i] * h[i] for i in range(len(h))) + b[j] for j in range(len(b))]
            mean = sum(h) / len(h)
            var = sum((v - mean) ** 2 for v in h) / len(h)
            g, beta = tensors[f"layers.{4 * block + 1}.weight"], tensors[f"layers.{4 * block + 1}.bias"]
            h = [(v - mean) / math.sqrt(var + 1e-5) * g[j] + beta[j] for j, v in enumerate(h)]
            h = [0.5 * v * (1 + math.erf(v / math.sqrt(2))) for v in h]
        w, b = tensors[f"layers.{4 * len(hidden)}.weight"], tensors[f"layers.{4 * len(hidden)}.bias"]
        z = [sum(w[j][i] * h[i] for i in range(len(h))) + b[j] for j in range(len(b))]
        out.append([1 / (1 + math.exp(-v / temperature)) for v in z])
    return np.array(out)


class FakeEncoder:
    """Deterministic unit vectors; counts calls."""

    def __init__(self):
        self.calls = 0

    def __call__(self, texts):
        self.calls += 1
        rng = np.random.default_rng(len(texts[0]))
        v = rng.normal(size=(len(texts), DIM)).astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


@pytest.fixture
def models_dir(tmp_path):
    make_head(tmp_path / "research_area", ["cs.CV", "cs.LG", "q-bio.QM"], hidden=(4, 3), temperature=1.5)
    make_head(tmp_path / "task_types", ["image-classification", "text-generation"], hidden=(), seed=1)
    return tmp_path


@pytest.fixture
def fake_models(models_dir):
    models = TrainedModels(models_dir, encoder=FakeEncoder())
    set_trained_models(models)
    yield models
    set_trained_models(None)


def test_safetensors_round_trip(tmp_path):
    a = np.arange(6, dtype=np.float32).reshape(2, 3)
    write_safetensors(tmp_path / "w.safetensors", {"a": a, "b": np.ones(2, dtype=np.float32)})
    loaded = load_safetensors(tmp_path / "w.safetensors")
    assert np.array_equal(loaded["a"], a) and loaded["b"].tolist() == [1.0, 1.0]


@pytest.mark.parametrize("hidden", [(), (4,), (5, 3)])
def test_forward_pass_matches_reference(tmp_path, hidden):
    tensors = make_head(tmp_path / "m", ["a", "b", "c"], hidden=hidden, temperature=1.7)
    head = TrainedHead(tmp_path / "m")
    x = np.random.default_rng(3).normal(size=(4, DIM)).astype(np.float32)
    assert np.allclose(head.probabilities(x), reference_probs(tensors, hidden, x, 1.7), atol=1e-5)


def test_top_k_is_sorted_and_flags_threshold(tmp_path):
    make_head(tmp_path / "m", ["a", "b", "c", "d"], threshold=0.5)
    head = TrainedHead(tmp_path / "m")
    x = np.random.default_rng(5).normal(size=DIM).astype(np.float32)
    top = head.top_k(x, 3)
    probs = [t["probability"] for t in top]
    assert len(top) == 3 and probs == sorted(probs, reverse=True)
    assert top[0]["above_threshold"] is True  # the top label always counts, as in evaluation
    assert all(t["above_threshold"] == (t["probability"] >= 0.5) for t in top[1:])
    assert top[0]["name"] == top[0]["code"].upper()


def test_label_count_mismatch_is_rejected(tmp_path):
    make_head(tmp_path / "m", ["a", "b"])
    config = json.loads((tmp_path / "m" / "head.json").read_text())
    config["labels"].append({"code": "c"})
    (tmp_path / "m" / "head.json").write_text(json.dumps(config))
    with pytest.raises(ValueError):
        TrainedHead(tmp_path / "m")


def test_missing_and_broken_models_degrade_gracefully(tmp_path):
    make_head(tmp_path / "task_types", ["x", "y"])
    (tmp_path / "research_area").mkdir()
    (tmp_path / "research_area" / "head.json").write_text("{not json")
    models = TrainedModels(tmp_path, encoder=FakeEncoder())
    assert models.available("task_types") and not models.available("research_area")
    assert "could not load" in models.status()["research_area"]["problem"]
    nothing = TrainedModels(None, encoder=FakeEncoder())
    assert nothing.status() == {
        "research_area": {"available": False, "problem": "weights not found"},
        "task_types": {"available": False, "problem": "weights not found"},
    }


def test_endpoints(client, student, fake_models):
    r = client.post(
        "/api/ml/research-area", json={"text": "leaf disease photos", "top_k": 2}, headers=student.headers
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model"] == "research_area" and len(body["labels"]) == 2
    assert {"code", "name", "probability", "above_threshold"} <= set(body["labels"][0])
    r = client.post("/api/ml/task-types", json={"text": "leaf disease photos"}, headers=student.headers)
    assert r.status_code == 200 and len(r.json()["labels"]) == 2  # only 2 labels exist
    status = client.get("/api/ml/trained-models", headers=student.headers).json()
    assert [m["name"] for m in status["models"]] == ["research_area", "task_types"]
    assert all(m["available"] for m in status["models"])


def test_endpoints_require_login_and_valid_input(client, student, fake_models):
    assert client.post("/api/ml/research-area", json={"text": "abc"}).status_code == 401
    r = client.post("/api/ml/research-area", json={"text": "ab"}, headers=student.headers)
    assert r.status_code == 422
    r = client.post("/api/ml/task-types", json={"text": "abcd", "top_k": 50}, headers=student.headers)
    assert r.status_code == 422


def test_endpoints_return_503_when_unavailable(client, student):
    set_trained_models(TrainedModels(None, encoder=FakeEncoder()))
    try:
        r = client.post("/api/ml/research-area", json={"text": "some idea"}, headers=student.headers)
        assert r.status_code == 503 and "not available" in r.json()["detail"]
        models = client.get("/api/ml/trained-models", headers=student.headers).json()["models"]
        assert not any(m["available"] for m in models)
    finally:
        set_trained_models(None)


def _ctx(session, project):
    return ToolContext(session=session, project=project, run_id=None, agent="scope")


def test_classify_tool_uses_project_text(session, project, fake_models):
    spec = registry.get_tool("classify_project")
    assert spec is not None and registry.validate_input(spec.input_schema, {"text": ""}) == []
    out = asyncio.run(spec.handler(_ctx(session, project), {"text": ""}))
    assert set(out.output) == {"research_area", "task_types"}
    assert out.output["research_area"][0]["code"] in {"cs.CV", "cs.LG", "q-bio.QM"}
    assert out.summary.startswith("areas: ")


def test_classify_tool_errors_when_models_missing(session, project):
    set_trained_models(TrainedModels(None, encoder=FakeEncoder()))
    try:
        with pytest.raises(ToolError):
            asyncio.run(
                registry.get_tool("classify_project").handler(_ctx(session, project), {"text": "x y z"})
            )
    finally:
        set_trained_models(None)


def test_scope_and_dataset_agents_have_the_tool():
    from app.agents.seed import load_seed_agents

    agents = load_seed_agents()
    for key in ("scope", "datasets"):
        assert "classify_project" in agents[key]["tools"]
        assert "classify_project" in agents[key]["system_prompt"]


def test_top_label_always_counts_as_predicted(tmp_path):
    make_head(tmp_path / "m", ["a", "b", "c"], threshold=0.9999)
    head = TrainedHead(tmp_path / "m")
    top = head.top_k(np.random.default_rng(1).normal(size=DIM).astype(np.float32), 3)
    assert top[0]["above_threshold"] is True
    assert [t["above_threshold"] for t in top[1:]] == [t["probability"] >= 0.9999 for t in top[1:]]


def test_long_text_is_cut_not_rejected(client, student, fake_models):
    seen = []
    encoder = fake_models._encoder

    def spy(texts):
        seen.extend(texts)
        return encoder(texts)

    fake_models._encoder = spy
    r = client.post("/api/ml/task-types", json={"text": "x" * 20_000}, headers=student.headers)
    assert r.status_code == 200 and len(seen[0]) == 8000


def test_encoder_failure_disables_models(models_dir, monkeypatch, session, project):
    import app.trained_models.service as service

    calls = []

    def broken(settings):
        calls.append(1)
        raise OSError("no network")

    monkeypatch.setattr(service, "default_encoder", broken)
    models = TrainedModels(models_dir)
    assert models.available("research_area")
    with pytest.raises(OSError):
        models.classify("research_area", "some idea", 3)
    assert not models.available("research_area") and len(calls) == 1
    assert "embedding model failed" in models.status()["research_area"]["problem"]
    set_trained_models(models)
    try:
        with pytest.raises(ToolError):
            asyncio.run(
                registry.get_tool("classify_project").handler(_ctx(session, project), {"text": "x y z"})
            )
    finally:
        set_trained_models(None)


def test_tool_turns_encoder_errors_into_tool_errors(models_dir, session, project):
    def boom(texts):
        raise RuntimeError("encoder crashed")

    set_trained_models(TrainedModels(models_dir, encoder=boom))
    try:
        with pytest.raises(ToolError):
            asyncio.run(
                registry.get_tool("classify_project").handler(_ctx(session, project), {"text": "x y z"})
            )
    finally:
        set_trained_models(None)


def test_bad_summary_file_is_ignored(models_dir):
    (models_dir / "task_types" / "summary.json").write_text("{broken")
    models = TrainedModels(models_dir, encoder=FakeEncoder())
    assert models.summary("task_types") is None


VOCAB = ["neural", "networks", "neural networks", "cafe", "and", "graph"]
TFIDF_SETTINGS = {
    "lowercase": True,
    "strip_accents": "unicode",
    "token_pattern": r"(?u)\b\w\w+\b",
    "ngram_range": [1, 2],
    "sublinear_tf": True,
    "norm": "l2",
    "smooth_idf": True,
}


def add_wide(folder, n_labels, seed=7):
    """Turn a made-up head into a wide & deep one: TF-IDF files + int8 word weights."""
    rng = np.random.default_rng(seed)
    (folder / "vocabulary.json").write_text(json.dumps(VOCAB))
    save_hashed_vocabulary(VOCAB, folder)
    idf = np.array([1.5, 2.0, 3.0, 2.5, 1.1, 4.0], dtype=np.float32)
    np.save(folder / "idf.npy", idf)
    (folder / "settings.json").write_text(json.dumps(TFIDF_SETTINGS))
    q = rng.integers(-127, 128, size=(len(VOCAB), n_labels)).astype(np.int8)
    scale = rng.uniform(0.001, 0.02, size=len(VOCAB)).astype(np.float32)
    np.save(folder / "wide_int8.npy", q)
    np.save(folder / "wide_scale.npy", scale)
    head = json.loads((folder / "head.json").read_text())
    head["wide"] = {"vocabulary_size": len(VOCAB)}
    (folder / "head.json").write_text(json.dumps(head))
    return idf, q.astype(np.float32) * scale[:, None]


def test_tfidf_matches_the_definition(tmp_path):
    folder = tmp_path / "m"
    make_head(folder, ["a", "b"])
    idf, _ = add_wide(folder, 2)
    words = TfidfWords(folder)
    ids, values = words.vector("Neural networks, NEURAL networks and Café!")
    # neural x2, networks x2, "neural networks" x2, and x1, cafe x1 (accent removed); unknown pairs dropped
    raw = {
        0: (1 + math.log(2)) * idf[0],
        1: (1 + math.log(2)) * idf[1],
        2: (1 + math.log(2)) * idf[2],
        4: 1.0 * idf[4],
        3: 1.0 * idf[3],
    }
    norm = math.sqrt(sum(v * v for v in raw.values()))
    got = dict(zip(ids.tolist(), values.tolist(), strict=True))
    assert got == pytest.approx({k: v / norm for k, v in raw.items()})
    ids, values = words.vector("nothing known here")
    assert len(ids) == 0 and len(values) == 0


def test_tfidf_refuses_settings_and_files_it_does_not_implement(tmp_path):
    folder = tmp_path / "m"
    make_head(folder, ["a", "b"])
    add_wide(folder, 2)
    (folder / "settings.json").write_text(json.dumps({**TFIDF_SETTINGS, "norm": "l1"}))
    with pytest.raises(ValueError, match="norm"):
        TfidfWords(folder)
    (folder / "settings.json").write_text(json.dumps(TFIDF_SETTINGS))
    hashes = np.load(folder / "vocabulary_hash.npy")
    np.save(folder / "vocabulary_hash.npy", hashes[::-1].copy())
    with pytest.raises(ValueError, match="sorted"):
        TfidfWords(folder)


def test_wide_weights_must_fit_the_vocabulary(tmp_path):
    folder = tmp_path / "m"
    make_head(folder, ["a", "b"])
    add_wide(folder, 2)
    np.save(folder / "wide_int8.npy", np.zeros((len(VOCAB) + 1, 2), dtype=np.int8))
    with pytest.raises(ValueError, match="do not fit"):
        TrainedHead(folder)


def test_wide_deep_adds_word_weights_to_the_mlp(tmp_path):
    folder = tmp_path / "m"
    tensors = make_head(folder, ["a", "b", "c"], hidden=(4,), temperature=1.3)
    _, wide = add_wide(folder, 3)
    head = TrainedHead(folder)
    x = np.random.default_rng(2).normal(size=(2, DIM)).astype(np.float32)
    texts = ["graph neural networks", "no known words"]
    ids, values = head.words.vector(texts[0])
    deep = reference_probs(tensors, (4,), x, 1.0)  # temperature 1 -> logits via inverse sigmoid
    deep_logits = np.log(deep / (1 - deep))
    expected = deep_logits.copy()
    expected[0] += (values[:, None] * wide[ids]).sum(0)
    got = head.logits(x, texts)
    assert np.allclose(got, expected, atol=1e-4)
    with pytest.raises(ValueError):
        head.logits(x)  # the wide part needs the texts


def test_wide_deep_model_serves_through_the_api(tmp_path, client, student):
    make_head(tmp_path / "research_area", ["cs.CV", "cs.LG"], hidden=(4,))
    add_wide(tmp_path / "research_area", 2)
    make_head(tmp_path / "task_types", ["image-classification", "text-generation"], hidden=())
    add_wide(tmp_path / "task_types", 2)
    set_trained_models(TrainedModels(tmp_path, encoder=FakeEncoder()))
    try:
        r = client.post(
            "/api/ml/research-area", json={"text": "graph neural networks"}, headers=student.headers
        )
        assert r.status_code == 200 and len(r.json()["labels"]) == 2
    finally:
        set_trained_models(None)
