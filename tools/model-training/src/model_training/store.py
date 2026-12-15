import json
import sqlite3
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = PROJECT_DIR.parents[1]
DB_PATH = PROJECT_DIR / "data.db"
OUT_DIR = PROJECT_DIR / "out"
NEWS_JSONL = REPO_ROOT / "tools" / "get-news" / "dist" / "news.jsonl"
LABELS_JSON = REPO_ROOT / "api" / "labels.json"

# labeled_at NULL = not reviewed yet; reviewed with zero labels is a valid answer.
SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    labeled_at TEXT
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
    return db


def flatten(node: dict | list, prefix: str = "") -> list[str]:
    """Same as scripts/gen-labels.mjs: nested labels.json -> full a.b.c paths."""
    if isinstance(node, list):
        return [prefix + leaf for leaf in node]
    return [p for k, v in node.items() for p in flatten(v, f"{prefix}{k}.")]


def all_labels(path: Path = LABELS_JSON) -> list[str]:
    return flatten(json.loads(path.read_text("utf-8")))


def import_jsonl(db: sqlite3.Connection, path: Path = NEWS_JSONL) -> int:
    """Upsert by newsId. Text is stored as-is: get-news already normalized it."""
    rows = []
    for n, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not row.get("id"):
            raise ValueError(f"{path.name}:{n}: missing id, re-run get-news")
        rows.append((row["id"], row["title"], row["content"]))
    with db:
        db.executemany(
            "INSERT INTO news (id, title, content) VALUES (?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET title = excluded.title, content = excluded.content",
            rows,
        )
    return len(rows)


def list_news(db: sqlite3.Connection, unlabeled: bool = False) -> list[sqlite3.Row]:
    where = " WHERE labeled_at IS NULL" if unlabeled else ""
    return db.execute(
        f"SELECT id, title, labeled_at IS NOT NULL AS labeled FROM news{where}"
        " ORDER BY CAST(id AS INTEGER) DESC"
    ).fetchall()


def get_news(db: sqlite3.Connection, news_id: str) -> dict | None:
    row = db.execute("SELECT * FROM news WHERE id = ?", (news_id,)).fetchone()
    if row is None:
        return None
    labels = db.execute(
        "SELECT label FROM labels WHERE news_id = ? ORDER BY label", (news_id,)
    ).fetchall()
    return {
        "id": row["id"],
        "title": row["title"],
        "content": row["content"],
        "labeled": row["labeled_at"] is not None,
        "labels": [r["label"] for r in labels],
    }


def set_labels(db: sqlite3.Connection, news_id: str, labels: list[str]) -> None:
    with db:
        db.execute("DELETE FROM labels WHERE news_id = ?", (news_id,))
        db.executemany(
            "INSERT INTO labels (news_id, label) VALUES (?, ?)",
            [(news_id, label) for label in set(labels)],
        )
        db.execute(
            "UPDATE news SET labeled_at = datetime('now') WHERE id = ?", (news_id,)
        )


def labeled_dataset(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute(
        "SELECT n.id, n.title, n.content, group_concat(l.label, char(10)) AS labels"
        " FROM news n LEFT JOIN labels l ON l.news_id = n.id"
        " WHERE n.labeled_at IS NOT NULL GROUP BY n.id ORDER BY n.id"
    ).fetchall()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "content": r["content"],
            "labels": r["labels"].split("\n") if r["labels"] else [],
        }
        for r in rows
    ]
