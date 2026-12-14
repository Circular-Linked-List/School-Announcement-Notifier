# Note

> 可能很亂

## 架構

預計使用ort跑ONNX格式的模型
然後跑在Oracle Always Free上

## 屬性

### 格式

d是leaf node, 一份資料的類別只由leaf node定義
e.g.

- 正確: a.b.c.d, a.b.c.e, a.x.y
- 錯誤: a.b, a.y, a.b.c

```jsonc
// a.b.c.d
// a.b.c.e
// a.x.y
{
  "a": {
    "b": {
      "c": ["d", "e"],
    },
    "x": ["y"],
  },
}
```

e.g.

```jsonc
// competition.language.english
// competition.language.mandarin
// competition.language.writring
{
  "competition": {
    "language": ["english", "mandarin", "writring"],
  },
}
```

### 型別一致性(web/backend)

使用 openapi 生成型別
