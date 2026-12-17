import asyncio
import sys
from typing import Literal

from fastapi import FastAPI, HTTPException, Response, WebSocket
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import store

app = FastAPI(title="model-training")
Split = Literal["pool", "val", "test"]
# Handlers are async def, so every query runs on the event loop thread.
db = store.connect()


class NewsSummary(BaseModel):
    id: str
    title: str
    labeled: bool
    skipped: bool
    labels: list[str]


class News(NewsSummary):
    content: str


class Stats(BaseModel):
    total: int
    labeled: int
    skipped: int
    per_label: dict[str, int]


class Imported(BaseModel):
    imported: int


class TrainStatus(BaseModel):
    running: bool


@app.post("/api/import")
async def import_news(
    source: Literal["news"] | Split = "news",
    labels: Literal["overwrite", "skip"] | None = None,
) -> Imported:
    path = store.DATA_DIR / f"{source}.jsonl"
    split = None if source == "news" else source
    try:
        return Imported(imported=store.import_jsonl(db, path, split, labels))
    except FileNotFoundError:
        raise HTTPException(400, f"{path.name} not found in tools/get-news/dist")
    except store.LabeledRows as e:
        raise HTTPException(409, f"{e.count} announcements in {path.name} carry labels")
    except (ValueError, KeyError) as e:
        raise HTTPException(400, f"bad {path.name}: {e}")


@app.get("/api/export", response_class=Response)
async def export_news(
    status: Literal["all", "labeled", "unlabeled"] = "all",
) -> Response:
    return Response(
        store.to_jsonl(store.dataset(db, status)),
        media_type="application/x-ndjson",
        headers={
            "content-disposition": f'attachment; filename="export-{status}.jsonl"'
        },
    )


@app.get("/api/news")
async def list_news(
    status: Literal["all", "unlabeled", "labeled", "skipped"] = "all",
    q: str = "",
    label: str = "",
    split: Literal[""] | Split = "",
) -> list[NewsSummary]:
    return [NewsSummary(**r) for r in store.list_news(db, status, q, label, split)]


@app.get("/api/news/{news_id}")
async def get_news(news_id: str) -> News:
    news = store.get_news(db, news_id)
    if news is None:
        raise HTTPException(404, "news not found")
    return News(**news)


@app.put("/api/news/{news_id}/labels")
async def put_labels(news_id: str, labels: list[str]) -> News:
    # Only full leaf paths from api/labels.json are valid labels.
    invalid = sorted(set(labels) - set(store.all_labels()))
    if invalid:
        raise HTTPException(422, f"invalid labels: {invalid}")
    if store.get_news(db, news_id) is None:
        raise HTTPException(404, "news not found")
    store.set_labels(db, news_id, labels)
    return News(**store.get_news(db, news_id))


@app.post("/api/news/{news_id}/skip")
async def skip_news(news_id: str) -> News:
    if store.get_news(db, news_id) is None:
        raise HTTPException(404, "news not found")
    store.skip(db, news_id)
    return News(**store.get_news(db, news_id))


@app.get("/api/stats")
async def get_stats() -> Stats:
    return Stats(**store.stats(db))


@app.get("/api/labels")
async def get_labels() -> list[str]:
    return store.all_labels()


class Job:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.done = False
        self.cond = asyncio.Condition()
        self.task: asyncio.Task | None = None

    async def run(self) -> None:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            "-m",
            "model_training.train",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        assert proc.stdout
        async for raw in proc.stdout:
            await self.push(raw.decode(errors="replace").rstrip())
        code = await proc.wait()
        await self.push(f"exit code {code}", done=True)

    async def push(self, line: str, done: bool = False) -> None:
        async with self.cond:
            self.lines.append(line)
            self.done = done
            self.cond.notify_all()


# ponytail: one job at a time, log kept in memory only (lost on server restart).
job: Job | None = None


@app.post("/api/train", responses={409: {"description": "already running"}})
async def start_training() -> TrainStatus:
    global job
    if job and not job.done:
        raise HTTPException(409, "training already running")
    job = Job()
    job.task = asyncio.create_task(job.run())
    return TrainStatus(running=True)


@app.get("/api/train")
async def training_status() -> TrainStatus:
    return TrainStatus(running=bool(job and not job.done))


@app.websocket("/api/train/ws")
async def training_log(ws: WebSocket) -> None:
    """Replays the current job's log from the start, then streams new lines."""
    await ws.accept()
    j, i = job, 0
    while j:
        async with j.cond:
            await j.cond.wait_for(lambda i=i: i < len(j.lines) or j.done)
            new, done = j.lines[i:], j.done
        for line in new:
            await ws.send_text(line)
        i += len(new)
        if done:
            break
    await ws.close()


dist = store.PROJECT_DIR / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
