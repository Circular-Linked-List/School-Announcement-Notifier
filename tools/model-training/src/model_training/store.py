import json
import sqlite3
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = PROJECT_DIR.parents[1]
DB_PATH = PROJECT_DIR / "data.db"
OUT_DIR = PROJECT_DIR / "out"
DATA_DIR = REPO_ROOT / "tools" / "get-news" / "dist"
LABELS_JSON = REPO_ROOT / "api" / "labels.json"

# labeled_at NULL = not reviewed yet; reviewed with zero labels is a valid answer.
# skipped_at = reviewed but left out of training. At most one of the two is set.
SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    labeled_at TEXT,
    skipped_at TEXT,
    split TEXT
);
CREATE TABLE IF NOT EXISTS labels (
    news_id TEXT NOT NULL REFERENCES news(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    PRIMARY KEY (news_id, label)
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    # ponytail: add-column migrations only; switch to user_version steps if more is needed.
    columns = {r["name"] for r in db.execute("PRAGMA table_info(news)")}
    for column in ("skipped_at", "split"):
        if column not in columns:
            db.execute(f"ALTER TABLE news ADD COLUMN {column} TEXT")
    return db


def flatten(node: dict | list, prefix: str = "") -> list[str]:
    """Same as scripts/gen-labels.mjs: nested labels.json -> full a.b.c paths."""
    if isinstance(node, list):
        return [prefix + leaf for leaf in node]
    return [p for k, v in node.items() for p in flatten(v, f"{prefix}{k}.")]


def all_labels(path: Path = LABELS_JSON) -> list[str]:
    return flatten(json.loads(path.read_text("utf-8")))


class LabeledRows(Exception):
    """The file carries labels and the caller has not said what to do with them."""

    def __init__(self, count: int):
        super().__init__(f"{count} rows carry labels")
        self.count = count


def import_jsonl(
    db: sqlite3.Connection,
    path: Path,
    split: str | None = None,
    labels: str | None = None,
) -> int:
    """Upsert by newsId. Text is stored as-is: get-news already normalized it.

    split=None (news.jsonl) leaves an already assigned split alone.
    labels: rows with a non-empty "labels", or "labeled": true (reviewed, no label
    applies), raise LabeledRows unless labels is "overwrite" (replace stored
    labels) or "skip" (text only).
    """
    rows = []
    labeled = {}
    for n, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not row.get("id"):
            raise ValueError(f"{path.name}:{n}: missing id, re-run get-news")
        rows.append((row["id"], row["title"], row["content"], split))
        if row.get("labels") or row.get("labeled"):
            labeled[row["id"]] = row.get("labels") or []
    if labeled and labels is None:
        raise LabeledRows(len(labeled))
    with db:
        db.executemany(
            "INSERT INTO news (id, title, content, split) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET title = excluded.title, content = excluded.content,"
            " split = coalesce(excluded.split, split)",
            rows,
        )
    if labels == "overwrite":
        for news_id, ls in labeled.items():
            set_labels(db, news_id, ls)
    return len(rows)


STATUS_WHERE = {
    "all": "1",
    "unlabeled": "labeled_at IS NULL AND skipped_at IS NULL",
    "labeled": "labeled_at IS NOT NULL",
    "skipped": "skipped_at IS NOT NULL",
}


def _labels_of(db: sqlite3.Connection, news_id: str) -> list[str]:
    rows = db.execute(
        "SELECT label FROM labels WHERE news_id = ? ORDER BY label", (news_id,)
    ).fetchall()
    return [r["label"] for r in rows]


def list_news(
    db: sqlite3.Connection,
    status: str = "all",
    q: str = "",
    label: str = "",
    split: str = "",
) -> list[dict]:
    """status is a STATUS_WHERE key; q matches the title; label keeps news that have it."""
    where, args = [STATUS_WHERE[status]], []
    if q:
        where.append("instr(title, ?) > 0")
        args.append(q)
    if label:
        where.append("id IN (SELECT news_id FROM labels WHERE label = ?)")
        args.append(label)
    if split:
        where.append("split = ?")
        args.append(split)
    rows = db.execute(
        "SELECT n.id, n.title, n.labeled_at IS NOT NULL AS labeled,"
        " n.skipped_at IS NOT NULL AS skipped,"
        " (SELECT group_concat(label, char(10)) FROM labels WHERE news_id = n.id) AS labels"
        f" FROM news n WHERE {' AND '.join(where)}"
        " ORDER BY CAST(n.id AS INTEGER) DESC",
        args,
    ).fetchall()
    return [
        {**dict(r), "labels": sorted(r["labels"].split("\n")) if r["labels"] else []}
        for r in rows
    ]


def get_news(db: sqlite3.Connection, news_id: str) -> dict | None:
    row = db.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "title": row["title"],
        "content": row["content"],
        "labeled": row["labeled_at"] is not None,
        "skipped": row["skipped_at"] is not None,
        "labels": _labels_of(db, news_id),
    }


def set_labels(db: sqlite3.Connection, news_id: str, labels: list[str]) -> None:
    with db:
        db.execute("DELETE FROM labels WHERE news_id = ?", (news_id,))
        db.executemany(
            "INSERT INTO labels (news_id, label) VALUES (?, ?)",
            [(news_id, label) for label in set(labels)],
        )
        db.execute(
            "UPDATE news SET labeled_at = datetime('now'), skipped_at = NULL WHERE id = ?",
            (news_id,),
        )


def skip(db: sqlite3.Connection, news_id: str) -> None:
    """Keeps any labels so an accidental skip loses nothing; they just leave the dataset."""
    with db:
        db.execute(
            "UPDATE news SET skipped_at = datetime('now'), labeled_at = NULL WHERE id = ?",
            (news_id,),
        )


def stats(db: sqlite3.Connection) -> dict:
    total, labeled, skipped = db.execute(
        "SELECT count(*), count(labeled_at), count(skipped_at) FROM news"
    ).fetchone()
    per_label = dict.fromkeys(all_labels(), 0)
    for r in db.execute(
        "SELECT l.label, count(*) AS n FROM labels l JOIN news n ON n.id = l.news_id"
        " WHERE n.labeled_at IS NOT NULL GROUP BY l.label"
    ):
        per_label[r["label"]] = r["n"]  # labels dropped from labels.json still show up
    return {
        "total": total,
        "labeled": labeled,
        "skipped": skipped,
        "per_label": per_label,
    }


def dataset(db: sqlite3.Connection, status: str = "labeled") -> list[dict]:
    """status is a STATUS_WHERE key. The flags tell "no label applies" from "not reviewed"."""
    rows = db.execute(
        "SELECT n.id, n.title, n.content, n.split,"
        " n.labeled_at IS NOT NULL AS labeled, n.skipped_at IS NOT NULL AS skipped,"
        " group_concat(l.label, char(10)) AS labels"
        " FROM news n LEFT JOIN labels l ON l.news_id = n.id"
        f" WHERE {STATUS_WHERE[status]} GROUP BY n.id ORDER BY n.id"
    ).fetchall()
    return [
        {
            **dict(r),
            "labeled": bool(r["labeled"]),
            "skipped": bool(r["skipped"]),
            "labels": sorted(r["labels"].split("\n")) if r["labels"] else [],
        }
        for r in rows
    ]


def to_jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
