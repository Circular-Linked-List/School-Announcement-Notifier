"""Training entry point. The server runs it as a subprocess and streams stdout to the UI.

Fine-tunes a Chinese BERT on split "pool", picks the epoch and threshold on "val", scores
"test" once, and writes everything news-updater needs to out/:
  model.onnx      input_ids, attention_mask, token_type_ids (int64) -> logits
  tokenizer.json  for the Rust `tokenizers` crate, truncation included
  model.json      label order and threshold: a label applies if sigmoid(logit) >= threshold
"""

import argparse
import copy
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

from . import store

INPUTS = ["input_ids", "attention_mask", "token_type_ids"]


def to_text(row: dict) -> str:
    """The model input. news-updater has to build exactly the same string."""
    return f"{row['title']}\n{row['content']}"


def load_rows(path: Path | None) -> list[dict]:
    if path is None:
        return store.dataset(store.connect())
    # Not splitlines(): it also breaks on U+2028, which can appear inside a JSON string.
    with path.open(encoding="utf-8") as f:
        return [r for r in map(json.loads, f) if r["labeled"]]


def split_rows(rows: list[dict]) -> dict[str, list[dict]]:
    """Rows without a split are left out: prepare.py drops them as near-copies of val/test."""
    parts = {
        s: [r for r in rows if r["split"] == s and to_text(r).strip()]
        for s in ("pool", "val", "test")
    }
    missing = [s for s, part in parts.items() if not part]
    if missing:
        raise SystemExit(
            f"no labeled announcements in split {', '.join(missing)}. Run"
            " tools/get-news/prepare.py and import pool/val/test, or pass"
            " --data data/news-labeled.jsonl"
        )
    # Training one-hot encodes only known labels: an unknown one would become "no label".
    known = set(store.all_labels())
    unknown = Counter(
        label for part in parts.values() for r in part for label in r["labels"]
    )
    for label in known:
        del unknown[label]
    if unknown:
        listed = ", ".join(f"{label} ({n})" for label, n in unknown.most_common())
        raise SystemExit(f"labels not in api/labels.json: {listed}")
    return parts


def f1(tp: int, fp: int, fn: int) -> float:
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def counts(probs: list, golds: list, threshold: float) -> list[tuple[int, int, int]]:
    """(tp, fp, fn) per label."""
    out = []
    for ps, gs in zip(zip(*probs), zip(*golds)):
        hits = [(p >= threshold, g > 0.5) for p, g in zip(ps, gs)]
        out.append(
            (
                sum(p and g for p, g in hits),
                sum(p and not g for p, g in hits),
                sum(g and not p for p, g in hits),
            )
        )
    return out


def micro_f1(per_label: list[tuple[int, int, int]]) -> float:
    return f1(*map(sum, zip(*per_label)))


def best_threshold(probs: list, golds: list) -> tuple[float, float]:
    """(threshold, micro F1). One for all labels: most have too few val rows for their own."""
    grid = [i / 100 for i in range(10, 91, 5)]
    scores = {t: micro_f1(counts(probs, golds, t)) for t in grid}
    # Ties go to the threshold closest to 0.5.
    best = max(grid, key=lambda t: (scores[t], -abs(t - 0.5)))
    return best, scores[best]


def report(probs: list, golds: list, threshold: float, labels: list[str]) -> None:
    per_label = counts(probs, golds, threshold)
    print(f"{'label':<26}{'precision':>10}{'recall':>8}{'f1':>6}{'count':>7}")
    for label, (tp, fp, fn) in zip(labels, per_label):
        precision = f"{tp / (tp + fp):.2f}" if tp + fp else "-"
        recall = f"{tp / (tp + fn):.2f}" if tp + fn else "-"
        score = f"{f1(tp, fp, fn):.2f}" if tp + fp + fn else "-"
        print(f"{label:<26}{precision:>10}{recall:>8}{score:>6}{tp + fn:>7}")
    seen = [f1(*c) for c in per_label if c[0] + c[2]]
    exact = sum(
        all((p >= threshold) == (g > 0.5) for p, g in zip(ps, gs))
        for ps, gs in zip(probs, golds)
    )
    print(
        f"micro F1 {micro_f1(per_label):.3f}, macro F1 {sum(seen) / len(seen):.3f},"
        f" all labels right {exact / len(golds):.1%}",
        flush=True,
    )


def train(parts: dict[str, list[dict]], a: argparse.Namespace) -> None:
    # Imported here so the server and the tests run without the "train" dependency group.
    try:
        import onnxruntime
        import torch
        from transformers import (
            AutoModelForSequenceClassification,
            AutoTokenizer,
            get_linear_schedule_with_warmup,
        )
    except ImportError as e:
        raise SystemExit(
            f"{e}\nInstall the training packages: uv sync --all-packages --group train"
        )

    random.seed(a.seed)
    torch.manual_seed(a.seed)
    if torch.cuda.is_available():
        device = "cuda"
        print(f"device: {torch.cuda.get_device_name()}", flush=True)
    else:
        device = "mps" if torch.backends.mps.is_available() else "cpu"
        print(f"device: {device}", flush=True)
    # fp16 would need loss scaling, so older GPUs just use fp32.
    bf16 = device == "cuda" and torch.cuda.is_bf16_supported(including_emulation=False)

    labels = store.all_labels()
    golds = {
        s: [[float(label in r["labels"]) for label in labels] for r in part]
        for s, part in parts.items()
    }

    # The bare Rust tokenizer, so training runs the same code as news-updater.
    tokenizer = AutoTokenizer.from_pretrained(a.model).backend_tokenizer
    tokenizer.enable_truncation(a.max_length)
    tokenizer.no_padding()
    encoded = {
        s: [
            (e.ids, e.type_ids)
            for e in tokenizer.encode_batch([to_text(r) for r in part])
        ]
        for s, part in parts.items()
    }
    pad = tokenizer.token_to_id("[PAD]")

    def collate(items: list) -> dict:
        n = max(len(ids) for ids, _ in items)
        fill = lambda xs, value: list(xs) + [value] * (n - len(xs))
        return {
            "input_ids": torch.tensor([fill(ids, pad) for ids, _ in items]),
            "attention_mask": torch.tensor([fill([1] * len(i), 0) for i, _ in items]),
            "token_type_ids": torch.tensor([fill(types, 0) for _, types in items]),
        }

    model = AutoModelForSequenceClassification.from_pretrained(
        a.model, num_labels=len(labels), dtype=torch.float32
    ).to(device)

    def autocast():
        return torch.autocast(device, dtype=torch.bfloat16, enabled=bf16)

    def predict(split: str) -> list[list[float]]:
        model.eval()
        out = []
        with torch.inference_mode(), autocast():
            for i in range(0, len(encoded[split]), a.batch_size):
                batch = collate(encoded[split][i : i + a.batch_size]).items()
                logits = model(**{k: v.to(device) for k, v in batch}).logits
                out += logits.float().sigmoid().tolist()
        return out

    # Rare labels weigh more; the square root and the cap keep them from taking over.
    gold = torch.tensor(golds["pool"])
    positive = gold.sum(0).clamp(min=1)
    weight = ((len(gold) - positive) / positive).sqrt().clamp(1, 10).to(device)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=weight)

    optimizer = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    per_epoch = -(-len(gold) // a.batch_size)
    total = per_epoch * a.epochs
    schedule = get_linear_schedule_with_warmup(optimizer, total // 10, total)

    best = (-1.0, 0.5, None)
    order = list(range(len(gold)))
    for epoch in range(1, a.epochs + 1):
        model.train()
        random.shuffle(order)
        losses, start = [], time.monotonic()
        for step in range(1, per_epoch + 1):
            pick = order[(step - 1) * a.batch_size : step * a.batch_size]
            batch = collate([encoded["pool"][i] for i in pick]).items()
            with autocast():
                logits = model(**{k: v.to(device) for k, v in batch}).logits
            loss = loss_fn(logits.float(), gold[pick].to(device))
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad()
            if device == "mps" and step % 5 == 0:
                torch.mps.empty_cache()
            losses.append(loss.item())
            if step % 20 == 0 or step == per_epoch:
                print(
                    f"epoch {epoch}/{a.epochs} step {step}/{per_epoch}"
                    f" loss {sum(losses) / len(losses):.4f}"
                    f" {time.monotonic() - start:.0f}s",
                    flush=True,
                )
        threshold, score = best_threshold(predict("val"), golds["val"])
        print(f"  val micro F1 {score:.3f} at threshold {threshold}", flush=True)
        if score > best[0]:
            best = (score, threshold, copy.deepcopy(model.state_dict()))

    score, threshold, state = best
    model.load_state_dict(state)
    model.float().to("cpu").eval()
    print(f"best val micro F1 {score:.3f}, exporting", flush=True)

    store.OUT_DIR.mkdir(exist_ok=True)
    onnx_path = store.OUT_DIR / "model.onnx"
    # Two rows: torch.export fixes a dynamic dim whose example size is 1.
    example = collate(encoded["val"][:1] * 2)
    axes = {0: torch.export.Dim("batch"), 1: torch.export.Dim("tokens", max=512)}

    class Logits(torch.nn.Module):
        """Fixes the argument order and returns a plain tensor."""

        def __init__(self) -> None:
            super().__init__()
            self.model = model

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.model(
                input_ids=input_ids,
                attention_mask=attention_mask,
                token_type_ids=token_type_ids,
            ).logits

    torch.onnx.export(
        Logits().eval(),
        tuple(example[k] for k in INPUTS),
        onnx_path,
        input_names=INPUTS,
        output_names=["logits"],
        dynamic_shapes=tuple(axes for _ in INPUTS),
        dynamo=True,
        external_data=False,
        verbose=False,
    )
    tokenizer.save(str(store.OUT_DIR / "tokenizer.json"))
    (store.OUT_DIR / "model.json").write_text(
        json.dumps({"labels": labels, "threshold": threshold}, indent=2) + "\n", "utf-8"
    )

    # Score the exported file, not the PyTorch model: this is what runs in production.
    session = onnxruntime.InferenceSession(
        onnx_path, providers=["CPUExecutionProvider"]
    )
    probs = []
    for item in encoded["test"]:
        feed = {k: v.numpy() for k, v in collate([item]).items()}
        logits = torch.from_numpy(session.run(["logits"], feed)[0])
        probs += logits.sigmoid().tolist()
    print(f"\ntest ({len(probs)} announcements, {onnx_path.name})")
    report(probs, golds["test"], threshold, labels)
    size = onnx_path.stat().st_size / 1e6
    print(f"wrote {onnx_path} ({size:.0f} MB), tokenizer.json, model.json", flush=True)


def main() -> None:
    # Windows consoles and pipes may not default to UTF-8.
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data", type=Path, help="labeled JSONL to use instead of data.db")
    p.add_argument(
        "--model", default="hfl/chinese-macbert-base", help="BERT to start from"
    )
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--lr", type=float, default=3e-5)
    p.add_argument("--max-length", type=int, default=512, help="in tokens, at most 512")
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()

    rows = load_rows(a.data)
    parts = split_rows(rows)
    sizes = ", ".join(f"{s} {len(part)}" for s, part in parts.items())
    unused = len(rows) - sum(map(len, parts.values()))
    print(f"labeled announcements: {sizes}, unused {unused}", flush=True)
    in_pool = Counter(label for r in parts["pool"] for label in r["labels"])
    for label in store.all_labels():
        if in_pool[label] < 20:
            print(f"  few examples: {label} has {in_pool[label]} in pool", flush=True)
    train(parts, a)


if __name__ == "__main__":
    main()
