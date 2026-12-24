# Architecture

This document describes the high-level architecture of school-announcement-notifier.

> Status: early stage. Most of what follows is the intended design.

## Overview

The system collects announcements from the school website, classifies each one with a text-classification model, stores the results in Postgres, and makes them available on a website and through a Discord bot.

### Container diagram

```mermaid
flowchart LR
    user([Student / Discord member])
    school[School website<br/>nehs.cyc.edu.tw]
    discord[Discord]

    subgraph system[school-announcement-notifier]
        updater[news-updater<br/>Rust + ONNX<br/>Oracle Always Free]
        db[(Postgres)]
        api[api-service<br/>TypeScript<br/>CF Workers]
        web[web<br/>Next.js<br/>CF Workers]
        bot[dc-bot<br/>Go<br/>hosting TBD]
    end

    updater -->|fetch announcements, HTTPS| school
    updater -->|write news + labels| db
    api -.->|read / write| db
    web -.->|HTTP, OpenAPI| api
    bot -.->|HTTP, OpenAPI| api
    bot -.->|send notifications| discord
    user -.->|browse| web
    user -.->|read messages| discord
```

### Main flow: a new announcement

```mermaid
sequenceDiagram
    participant S as School website
    participant U as news-updater
    participant D as Postgres
    participant A as api-service
    participant B as dc-bot
    participant C as Discord

    U->>S: list latest announcements
    U->>S: fetch content of each new one
    U->>U: normalize, then classify (ONNX)
    U->>D: save announcement and labels
    B->>A: GET announcements not yet notified (polling)
    A->>D: query
    A-->>B: announcements
    B->>C: post message
    B->>A: mark as notified (authenticated)
    A->>D: update
```

## Code Map

### `apps/news-updater`

Gets the latest announcements, classifies them, and puts the results into the database. Written in Rust. Plans to run the ONNX model with `ort` on Azure Container Jobs.

### `apps/api-service`

The API service, deployed on Cloudflare Workers. Written in TypeScript.

### `apps/web`

The frontend, built with Next.js (through vinext) and running on Cloudflare Workers. Using SSR for the skeleton and CSR for the content. Written in TypeScript.

### `apps/dc-bot`

The Discord bot. Written in Go.

### `tools/get-news`

A manually triggered tool that fetches a target number of announcements (currently 100) and writes `news.jsonl`. Mostly used to collect training data. Written in JavaScript. It does not write to the database.

### `tools/model-training`

Local labeling + training tool for the classification model. A FastAPI backend (Python) stores imported announcements and labels in a local SQLite file (`data.db`) and runs training as a subprocess, streaming its log over a WebSocket. The UI in `frontend/` is React + Vite + shadcn/ui; its API types are generated from FastAPI's OpenAPI (`gen-types`). Start it with `nx run model-training:dev`.

Training fine-tunes a Chinese BERT on split `pool`, picks the epoch and the threshold on `val`, and scores `test`. It writes `model.onnx`, `tokenizer.json` and `model.json` (label order and threshold) to `out/`, for `news-updater` to load. It needs extra packages (several GB) and, in practice, an NVIDIA GPU:

```
uv sync --all-packages --group train
cd tools/model-training
uv run python -m model_training.train --data data/news-labeled.jsonl
```

Without `--data`, as when started from the UI, it trains on `data.db`. `data/news-labeled.jsonl` was labeled by Claude and has not been reviewed by a person, so test scores measure agreement with those labels.

### `api/`

The shared contract: `openapi.yaml` and the label definitions in `labels.json`.

### `scripts/`

`gen-labels.mjs` writes the label list from `api/labels.json` into `api/openapi.yaml`.

## Cross-Cutting Concerns

### Labels

- `api/labels.json` is the single source of truth. Edit it, then run `pnpm script:gen-labels`. Do not edit the enum in `openapi.yaml` by hand.
- A label is a full path from root to leaf, such as `competition.language`. Partial paths such as `competition` are not valid labels.

### Types

Types for the web and backend code are generated from `api/openapi.yaml`.

### Text preprocessing

The text used for training and the text used for inference must be processed the same way. `get-news` converts HTML to Markdown, removes images and bold markers, and applies NFKC normalization. `news-updater` has to match this, or model accuracy may drop. The model input is the title, a newline, then the content (`to_text` in `train.py`); `tokenizer.json` already includes the truncation.

### Identifying announcements

Use the school site's `newsId` as the unique key to tell which announcements are new. Edits to an existing announcement are not detected.

### Data access

Only `news-updater` (writes) and `api-service` (reads and writes) connect to Postgres. `web` and `dc-bot` go through `api-service`.
