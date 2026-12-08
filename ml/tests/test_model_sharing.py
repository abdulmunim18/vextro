"""Device choice, redaction of shared vocabularies and Git LFS pointer handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from sentiment import classifier
from sentiment.multilingual_tfidf import TfidfSentiment, build_pipeline, redact_long_numbers

PHONE = "00000000000"  # not a real number


def _fitted():
    texts = [f"good phone call {PHONE}", f"call {PHONE} good deal", "bad phone broke", "bad battery broke"]
    pipeline = build_pipeline(class_weight=None)
    pipeline.fit(texts, ["positive", "positive", "negative", "negative"])
    return pipeline, texts


def _vocabulary(pipeline) -> list[str]:
    return [term for _name, v in pipeline.named_steps["features"].transformer_list for term in v.vocabulary_]


def test_long_numbers_leave_the_vocabulary_without_changing_the_columns() -> None:
    pipeline, _texts = _fitted()
    size = len(_vocabulary(pipeline))
    before = pipeline.predict_proba(["good phone", "bad battery"])

    assert redact_long_numbers(pipeline) > 0

    assert not any(PHONE in term or term.strip() == "0000" for term in _vocabulary(pipeline))
    assert len(_vocabulary(pipeline)) == size
    assert pipeline.predict_proba(["good phone", "bad battery"]) == pytest.approx(before)


def test_saving_a_model_redacts_it(tmp_path: Path) -> None:
    pipeline, _texts = _fitted()
    TfidfSentiment(pipeline).save(tmp_path)
    loaded = TfidfSentiment.load(tmp_path)
    assert not any(PHONE in term for term in _vocabulary(loaded.pipeline))


def test_an_lfs_pointer_is_not_mistaken_for_weights(tmp_path: Path) -> None:
    pointer = tmp_path / "model.safetensors"
    pointer.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n")
    weights = tmp_path / "real.safetensors"
    weights.write_bytes(b"\0" * 4096)
    assert classifier.is_lfs_pointer(pointer)
    assert not classifier.is_lfs_pointer(weights)


def test_the_device_follows_the_gpu_and_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    torch = pytest.importorskip("torch")
    from shared.device import select_device

    monkeypatch.delenv("VEXTRO_DEVICE", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    assert select_device().type == "cpu"
    assert select_device("cuda").type == "cpu"  # asked for a GPU that is not there

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    assert select_device().type == "cuda"
    monkeypatch.setenv("VEXTRO_DEVICE", "cpu")
    assert select_device().type == "cpu"


def test_a_model_stays_on_the_cpu_when_the_gpu_cannot_take_it() -> None:
    torch = pytest.importorskip("torch")
    from shared.device import to_device

    class Full:
        def to(self, device):
            if device.type == "cuda":
                raise RuntimeError("CUDA out of memory")
            return self

    _model, device = to_device(Full(), torch.device("cuda"))
    assert device.type == "cpu"
