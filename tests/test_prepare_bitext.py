from itertools import combinations

from scripts.prepare_bitext import TARGET, assign, clean, groups, tokens


def test_clean() -> None:
    assert clean("  Ｈi\t THERE! ") == "Hi THERE!"
    assert groups(["ORDER 123!", "order 456"]) == [0, 0]


def test_components() -> None:
    texts = [
        "a b c d e f g",
        "a b c d e f",
        "a b c d e f h",
        "hello",
        "hello world",
        "x y z",
    ]
    for order in (texts, texts[::-1]):
        expected = list(range(len(order)))
        for i, j in combinations(range(len(order)), 2):
            a, b = (set(tokens(t)) for t in (order[i], order[j]))
            if len(a & b) / len(a | b) >= 0.85:
                low, high = sorted((expected[i], expected[j]))
                expected = [low if k == high else k for k in expected]
        assert groups(order) == expected


def test_balance() -> None:
    ids = list(range(20)) * 2
    labels = ["a"] * 20 + ["b"] * 20
    result = assign(ids, labels)
    assert result == assign(ids, labels)
    for s, fraction in TARGET.items():
        assert list(result.values()).count(s) == 20 * fraction
