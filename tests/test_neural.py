import pytest

torch = pytest.importorskip("torch")
from ml.training.neural import IntentLSTM, encode, sample


def test_padding_invariance() -> None:
    model = IntentLSTM(3, 4).eval()
    vocab = {"order": 2}
    short = encode(["order"], vocab)
    batch = encode(["order", "order order missing"], vocab)
    assert batch[0].tolist() == [[2, 0, 0], [2, 2, 1]]
    torch.testing.assert_close(model(*short)[0], model(*batch)[0])


def test_balanced_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "ml.training.neural.partition",
        lambda part: (["one", "two", "three", "four"], ["x", "x", "y", "y"], []),
    )
    assert sample("train", 1)[1] == ["x", "y"]
    assert sample("train", 1) == sample("train", 1)


def test_no_test_training() -> None:
    with pytest.raises(ValueError, match="Reserved"):
        sample("test", 1)


def test_cached_block_matches_standard_forward() -> None:
    from transformers import DistilBertConfig, DistilBertForSequenceClassification

    from ml.training.transfer import classify, prefix

    config = DistilBertConfig(
        vocab_size=20,
        n_layers=2,
        n_heads=2,
        dim=16,
        hidden_dim=32,
        attn_implementation="eager",
    )
    model = DistilBertForSequenceClassification(config).eval()
    ids = torch.tensor([[2, 3, 4], [2, 4, 0]])
    mask = ids.ne(0).long()
    cached = prefix(model, ids, mask)
    actual = classify(model, cached, mask)
    torch.testing.assert_close(actual, model(ids, mask).logits)
    actual.sum().backward()
    assert (
        model.distilbert.transformer.layer[-1].attention.q_lin.weight.grad is not None
    )
    assert model.distilbert.transformer.layer[0].attention.q_lin.weight.grad is None


def test_confidence_policy() -> None:
    import numpy as np

    from ml.evaluation.final import calibration, cutoff, temperature

    conf = np.array([0.6] * 100 + [1.0] * 100)
    right = np.array([False] * 100 + [True] * 100)
    assert cutoff(conf, right) == 0.7
    report = calibration(conf, right, 0.7)
    assert report["coverage"] == 0.5
    assert report["accepted_error"] == 0
    assert report["ece"] == pytest.approx(0.3)
    assert cutoff(conf, ~np.ones(200, dtype=bool)) > 1
    assert temperature(np.array([[10.0, 0.0], [0.0, 10.0]]), np.array([1, 1])) > 1


def test_holdout_requires_freeze(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ml.evaluation import final

    monkeypatch.setattr(final, "FINAL", tmp_path / "report.json")
    monkeypatch.setattr(final, "FREEZE", tmp_path / "selection.json")
    monkeypatch.setattr(final, "digest", lambda path: "test")
    with pytest.raises(FileNotFoundError):
        final.main(True)
    final.FREEZE.write_text('{"inputs":{}}')
    with pytest.raises(ValueError, match="Input drift"):
        final.main(True)
    final.FINAL.write_text("{}")
    with pytest.raises(FileExistsError):
        final.main(True)
