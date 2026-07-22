import sys
from types import SimpleNamespace

from app.rag.modules.reranker import Reranker


def test_reranker_loads_on_cpu_without_accelerate(monkeypatch):
    calls = {}

    class FakeModel:
        def to(self, device):
            calls["device"] = str(device)
            return self

        def eval(self):
            calls["eval"] = True
            return self

    class FakeAutoModel:
        @staticmethod
        def from_pretrained(_model_name, **kwargs):
            calls["model_kwargs"] = kwargs
            return FakeModel()

    class FakeAutoTokenizer:
        @staticmethod
        def from_pretrained(_model_name, **kwargs):
            calls["tokenizer_kwargs"] = kwargs
            return object()

    fake_torch = SimpleNamespace(float32="float32", device=lambda value: value)
    fake_transformers = SimpleNamespace(
        AutoModelForSequenceClassification=FakeAutoModel,
        AutoTokenizer=FakeAutoTokenizer,
    )
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    reranker = Reranker(cache_dir="model-cache")

    assert "device_map" not in calls["model_kwargs"]
    assert calls["device"] == "cpu"
    assert calls["eval"] is True
    assert reranker._device == "cpu"


def test_reranker_exposes_candidate_scoring_contract(monkeypatch):
    class FakeModel:
        def to(self, _device):
            return self

        def eval(self):
            return self

    fake_transformers = SimpleNamespace(
        AutoModelForSequenceClassification=SimpleNamespace(
            from_pretrained=lambda *_args, **_kwargs: FakeModel()
        ),
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *_args, **_kwargs: object()),
    )
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(float32="float32", device=lambda value: value))
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    reranker = Reranker()

    assert callable(reranker.compute_score)
