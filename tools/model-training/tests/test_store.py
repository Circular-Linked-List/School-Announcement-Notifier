"""Run: uv run python tests/test_store.py"""

import json
import tempfile
from pathlib import Path

from model_training import store


def test_store() -> None:
    assert store.flatten({"a": {"b": ["c", "d"]}, "e": ["f"]}) == [
        "a.b.c",
        "a.b.d",
        "e.f",
    ]
    labels = store.all_labels()
    assert labels and all(l.count(".") >= 1 for l in labels)
    assert "competition" not in labels  # partial path is not a label

    db = store.connect(":memory:")
    with tempfile.TemporaryDirectory() as tmp:
        jsonl = Path(tmp) / "news.jsonl"
        rows = [{"id": "2", "title": "t2", "content": "c2"}]
        rows.append({"id": "10", "title": "t10", "content": "c10"})
        jsonl.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")

        assert store.import_jsonl(db, jsonl) == 2
        store.set_labels(db, "2", [labels[0], labels[0]])
        store.set_labels(db, "10", [])  # reviewed, no label applies
        # Re-import: no duplicates, labels kept, content updated.
        rows[0]["title"] = "t2-edited"
        jsonl.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
        assert store.import_jsonl(db, jsonl) == 2

        ids = lambda **kw: [r["id"] for r in store.list_news(db, **kw)]
        assert ids() == ["10", "2"]
        assert ids(status="unlabeled") == []
        assert ids(q="t2-ed") == ["2"] and ids(label=labels[0]) == ["2"]
        assert store.list_news(db)[1]["labels"] == [labels[0]]
        news = store.get_news(db, "2")
        assert news and news["title"] == "t2-edited" and news["labels"] == [labels[0]]

        ds = {d["id"]: d["labels"] for d in store.dataset(db)}
        assert ds == {"2": [labels[0]], "10": []}

        # Skip keeps the labels but takes the item out of the dataset and stats.
        store.skip(db, "2")
        assert ids(status="skipped") == ["2"] and ids(status="labeled") == ["10"]
        assert store.get_news(db, "2")["labels"] == [labels[0]]
        assert [d["id"] for d in store.dataset(db)] == ["10"]
        st = store.stats(db)
        assert (st["total"], st["labeled"], st["skipped"]) == (2, 1, 1)
        assert st["per_label"][labels[0]] == 0
        store.set_labels(db, "2", [labels[0]])  # labeling again un-skips
        assert (
            ids(status="skipped") == [] and store.stats(db)["per_label"][labels[0]] == 1
        )

        # A split import tags rows; a later plain import keeps the tag.
        jsonl.write_text(json.dumps(rows[0]) + "\n", "utf-8")
        store.import_jsonl(db, jsonl, "test")
        store.import_jsonl(db, jsonl)
        assert ids(split="test") == ["2"] and ids(split="val") == []
        assert {d["id"]: d["split"] for d in store.dataset(db)}["2"] == "test"

        # Export by status; "all" keeps the flags that tell the rows apart.
        store.skip(db, "10")
        exported = lambda status: [d["id"] for d in store.dataset(db, status)]
        assert exported("labeled") == ["2"] and exported("unlabeled") == []
        assert exported("all") == ["10", "2"]
        first = json.loads(store.to_jsonl(store.dataset(db, "all")).splitlines()[0])
        assert first["skipped"] is True and first["labeled"] is False

        jsonl.write_text('{"title": "no id", "content": "x"}\n', "utf-8")
        try:
            store.import_jsonl(db, jsonl)
            raise AssertionError("expected ValueError for row without id")
        except ValueError:
            pass


def test_import_labeled_rows() -> None:
    db = store.connect(":memory:")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "x.jsonl"
        row = {"id": "1", "title": "t", "content": "c", "labels": ["a.b"]}
        f.write_text(json.dumps(row) + "\n", "utf-8")
        try:
            store.import_jsonl(db, f)
            raise AssertionError("expected LabeledRows")
        except store.LabeledRows:
            pass
        store.import_jsonl(db, f, labels="skip")
        assert store.get_news(db, "1")["labels"] == []
        store.import_jsonl(db, f, labels="overwrite")
        assert store.get_news(db, "1")["labels"] == ["a.b"]

        # Reviewed with no label applying: still counts as labeled.
        row = {"id": "2", "title": "t", "content": "c", "labels": [], "labeled": True}
        f.write_text(json.dumps(row) + "\n", "utf-8")
        try:
            store.import_jsonl(db, f)
            raise AssertionError("expected LabeledRows")
        except store.LabeledRows:
            pass
        store.import_jsonl(db, f, labels="overwrite")
        assert [d["id"] for d in store.dataset(db, "labeled")] == ["1", "2"]


if __name__ == "__main__":
    test_store()
    test_import_labeled_rows()
    print("ok")
