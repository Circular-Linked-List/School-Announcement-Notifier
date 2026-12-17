"""去重分組並切出 test / val / pool。用法: python prepare.py news.jsonl [--by-id] [--threshold 0.8]"""

import argparse
import re
import unicodedata
from collections import Counter

import numpy as np
import pandas as pd
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import TfidfVectorizer

p = argparse.ArgumentParser()
p.add_argument("input")
p.add_argument(
    "--by-id", action="store_true", help="id 是遞增流水號時，用最新的當 test"
)
p.add_argument("--threshold", type=float, default=0.80)
a = p.parse_args()

df = pd.read_json(a.input, lines=True, dtype={"id": str}).fillna(
    {"title": "", "content": ""}
)


def nfkc(s):
    return unicodedata.normalize("NFKC", s)


def clean_lines(s):
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", nfkc(s))  # markdown 連結只留文字
    s = re.sub(r"https?://[^\s\])]+", "", s)
    return [x for x in (re.sub(r"[\s*#>|`]+", "", l) for l in s.splitlines()) if x]


# 1. 標題加內文完全相同：直接刪
full = (df.title + df.content).map(lambda s: re.sub(r"\s+", "", nfkc(s)))
n_raw = len(df)
df = df[~full.duplicated()].reset_index(drop=True)

# 2. 拿掉很多篇都出現的固定行；標題的【轉知】等標籤不列入比較
lines = df.content.map(clean_lines)
count = Counter(x for ls in lines for x in set(ls))
limit = max(20, len(df) * 0.05)
title = df.title.map(lambda s: re.sub(r"【[^】]*】|\s+", "", nfkc(s)))
body = title + lines.map(lambda ls: "".join(x for x in ls if count[x] <= limit))
body = body.str.replace(r"\d+", "0", regex=True)

# 3. 相似的分成同一組（不刪）
X = TfidfVectorizer(
    analyzer="char", ngram_range=(3, 5), sublinear_tf=True
).fit_transform(body)
sim = (X @ X.T).toarray()
_, df["group_id"] = connected_components(sim >= a.threshold, directed=False)

print("-- 門檻附近的配對，請人工檢查 --")
i, j = np.where(np.triu((sim >= a.threshold - 0.15) & (sim < a.threshold + 0.05), 1))
for k in np.random.default_rng(0).permutation(len(i))[:20]:
    x, y = i[k], j[k]
    print(
        f"{sim[x, y]:.2f}  {df.id[x]} {df.title[x][:30]}  <->  {df.id[y]} {df.title[y][:30]}"
    )

# 4. 切分：test / val 每組只取一則
one = df.groupby("group_id").sample(1, random_state=42)
if a.by_id:
    newest = df.id.astype(int).groupby(df.group_id).max()
    one = one.sort_values("group_id", key=lambda g: g.map(newest), ascending=False)
else:
    one = one.sample(frac=1, random_state=42)
n = min(300, len(one) // 4)
test, val = one.iloc[:n], one.iloc[n : 2 * n]
pool = df[~df.group_id.isin(one.iloc[: 2 * n].group_id)]

for name, part in [("test", test), ("val", val), ("pool", pool)]:
    if name != "pool":
        part = part.assign(labels=[[] for _ in range(len(part))])  # 人工填
    part.to_json(f"{name}.jsonl", orient="records", lines=True, force_ascii=False)

print(
    f"原始 {n_raw}，去重後 {len(df)}，組數 {df.group_id.nunique()}，最大組 {df.group_id.value_counts().max()}"
)
print(f"test {len(test)} / val {len(val)} / pool {len(pool)}")
