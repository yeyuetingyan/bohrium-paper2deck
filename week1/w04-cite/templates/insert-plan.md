# 插入计划模板（`--insert` 的输入）

用途：把"这句该引哪篇"这个**学术判断**留在人或 Agent 手里，工具只负责机械落点（定位句末、合并已有标记、参与重排、写改动记录）。

结构（`insert.schema.json` 为机器可校验版本）：

```json
{
  "schema": "citekit/insert-plan/1.0",
  "items": [
    {"anchor": "长序列场景仍受限", "key": "child2019sparse"},
    {"anchor": "显示出跨模态潜力", "key": "dosovitskiy2021image", "note": "跨模态工作，需与 [7] 同时引"}
  ]
}
```

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `anchor` | 是 | 稿件里的**唯一**片段（建议 8–30 字）。不唯一或找不到都会报 `insert_anchor_not_found`，**不会猜** |
| `key` | 二选一 | 文献库里的 BibTeX key |
| `old` | 二选一 | 文献库中的原序号（顺序编码制稿件里更方便） |
| `note` | 否 | 备注，写进 `citation_map.json.insertions[].note`，供复核 |

## 落点规则

1. 从 `anchor` 结尾往后找**第一个句末标点**（`。．.!?！？`），把标记插在它**之前**——这是顺序编码制的惯例（`……仍受限[9]。`）。
2. 若该位置前紧邻已有标记（`[6]`），则合并成 `[6,9]`，不叠加两对方括号。
3. LaTeX 稿件插 `\cite{key}`；已有 `\cite{a}` 时合并成 `\cite{a,key}`。
4. 插入发生在**重排之前**，所以插进去的旧号会和原稿号一起参与首次出现排序。

## 三件事工具不做

- 不判断该句是否需要引用；
- 不挑选该引哪篇；
- `anchor` 不唯一时不替你选位置（报错，让人缩小锚点范围）。

## 一次插入 + 重排的完整调用

```bash
python scripts/run_cite.py \
  --manuscript paper.md --library refs.bib \
  --insert insert.json --out out
```

检查 `citation_map.json.insertions`（落点前后 60 字）与 `evidence` 里的 `kind: "insert"` 条目。
