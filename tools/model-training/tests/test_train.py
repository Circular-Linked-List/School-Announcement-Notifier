"""Run: uv run python tests/test_train.py"""

from model_training import train


def test_train() -> None:
    row = lambda split: {"title": "t", "content": "c", "split": split, "labels": []}
    parts = train.split_rows([row("pool"), row("val"), row("test"), row(None)])
    assert {s: len(p) for s, p in parts.items()} == {"pool": 1, "val": 1, "test": 1}
    try:
        train.split_rows([row("pool"), row("test")])
        raise AssertionError("expected SystemExit without a val split")
    except SystemExit as e:
        assert "split val" in str(e)
    bad = row("pool") | {"labels": ["no.such-label"]}
    try:
        train.split_rows([bad, row("val"), row("test")])
        raise AssertionError("expected SystemExit for an unknown label")
    except SystemExit as e:
        assert "no.such-label (1)" in str(e)

    golds = [[1.0, 0.0], [1.0, 1.0], [0.0, 0.0]]
    probs = [[0.9, 0.3], [0.4, 0.8], [0.2, 0.1]]
    assert train.counts(probs, golds, 0.5) == [(1, 0, 1), (1, 0, 0)]
    assert train.micro_f1([(1, 0, 1), (1, 0, 0)]) == 0.8
    assert train.micro_f1([(0, 0, 0)]) == 0.0
    assert train.best_threshold(probs, golds) == (0.4, 1.0)


if __name__ == "__main__":
    test_train()
    print("ok")
