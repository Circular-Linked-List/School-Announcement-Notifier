"""統計每則公告字數（標題+內文，不含空白）。用法: python count.py news.jsonl"""

import json
import sys
from bisect import bisect_left

EDGES = [
    100,
    200,
    300,
    500,
    800,
    1000,
    1500,
    2000,
    3000,
    5000,
]  # 各區間上限，可自行修改

rows = []
with open(sys.argv[1], encoding="utf-8-sig") as f:
    for line in f:
        if line.strip():
            r = json.loads(line)
            text = (r.get("title") or "") + (r.get("content") or "")
            rows.append((len("".join(text.split())), r.get("id")))
if not rows:
    sys.exit("沒有資料")

bins = [0] * (len(EDGES) + 1)
for n, _ in rows:
    bins[bisect_left(EDGES, n)] += 1

labels = [f"{lo + 1 if lo else 0}-{hi}" for lo, hi in zip([0] + EDGES, EDGES)] + [
    f"{EDGES[-1] + 1}+"
]
total, acc = len(rows), 0
print(f"{'字數':<10}{'筆數':>6}{'佔比':>8}{'累計':>8}")
for label, c in zip(labels, bins):
    acc += c
    print(
        f"{label:<12}{c:>6}{c / total:>9.1%}{acc / total:>9.1%}  {'#' * round(c / max(bins) * 30)}"
    )

rows.sort()
lens = [n for n, _ in rows]
pct = lambda q: lens[round(q * (total - 1))]
print(f"\n共 {total} 筆，中位數 {pct(0.5)}，P95 {pct(0.95)}，最長 {lens[-1]}")
print("最長 5 筆:", ", ".join(f"{i}({n})" for n, i in rows[::-1][:5]))
