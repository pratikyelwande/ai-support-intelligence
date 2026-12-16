import joblib
import pytest

from ml.evaluation.baselines import metrics
from ml.training.baselines import partition, search


def test_holdout_reserved():
    with pytest.raises(ValueError, match="Reserved"):
        partition("test")


@pytest.mark.parametrize("name", ["svm", "lr"])
def test_training(name, tmp_path):
    y = ["return", "order"] * 12
    x = [f"{label} item" for label in y]
    g = [i // 2 for i in range(len(y))]
    model = search(name)
    for train, val in model.cv.split(x, y, g):
        assert {g[i] for i in train}.isdisjoint(g[i] for i in val)
    pipe = model.fit(x, y, groups=g).best_estimator_
    path = tmp_path / "pipe.joblib"
    joblib.dump(pipe, path)
    restored = joblib.load(path)
    assert restored.predict(["order unseenword", "return"]).tolist() == [
        "order",
        "return",
    ]
    assert "unseenword" not in restored["tfidf"].vocabulary_


def test_error_direction():
    report = metrics(["x", "y", "x"], ["y", "y", "x"])
    assert report["matrix"] == [[1, 1], [0, 1]]
    assert report["top_errors"] == [(("x", "y"), 1)]
