"""Training entry point. The server runs it as a subprocess and streams stdout to the UI."""

import json
from collections import Counter

from . import store


def main() -> None:
    db = store.connect()
    data = store.labeled_dataset(db)
    print(f"labeled announcements: {len(data)}", flush=True)
    for label, n in sorted(Counter(l for d in data for l in d["labels"]).items()):
        print(f"  {label}: {n}", flush=True)

    store.OUT_DIR.mkdir(exist_ok=True)
    out = store.OUT_DIR / "dataset.jsonl"
    out.write_text(
        "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in data), "utf-8"
    )
    print(f"wrote {out}", flush=True)
    # ponytail: no model yet. Fine-tune + ONNX export (-> out/model.onnx) gets its own plan.
    print("model training not implemented yet", flush=True)


if __name__ == "__main__":
    main()
