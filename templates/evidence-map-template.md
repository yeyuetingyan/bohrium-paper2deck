# 页级证据映射模板（`evidence.json`）

`evidence.json` 由 `build_deck.py` 从 `plan.json` 生成，页脚来源行是它的投影。**两者必须逐字一致**：页脚写"图 1 p.3"，映射里就必须是 `page: 3, kind: figure, label: "图 1"`。

## 结构

```json
{
  "schema": "paper2deck-evidence/1.0",
  "paper": {"title": "<论文标题>", "pages": 15, "sha256_short": "<前 8 位>"},
  "slides": [
    {
      "slide_id": "s7",
      "title": "图 1｜本文方法与基线在长文档问答上的对比",
      "claim": "本方法在同样预算下比最强基线高 4.2 个点",
      "evidence": [
        {"page": 3, "kind": "figure", "label": "图 1",
         "quote": "Figure 1: Comparison of ... on long-document QA."},
        {"page": 4, "kind": "text", "label": "Section 4.1",
         "quote": "Our method improves the F1 score by 4.2 points over the strongest baseline."}
      ]
    }
  ],
  "summary": {"slides": 10, "slides_with_evidence": 10, "evidence_items": 13,
              "kinds": {"figure": 3, "table": 1, "text": 9}}
}
```

## 字段口径

| 字段 | 要求 |
|---|---|
| `page` | **整数**页码（PDF 物理页，从 1 开始），不是论文印刷页码 |
| `kind` | `figure` / `table` / `section` / `text` 之一 |
| `label` | 论文里的原始标签：`图 1`、`表 2`、`Section 4.1`；`text` 类可写小节名 |
| `quote` | **逐字**出现在该页的短句（可跨行，但不得改字、不得加省略号） |

## 三条硬规矩（`verify_evidence.py` 会逐条查）

1. 页码在 `1..pages` 内；
2. `quote` 重开 PDF 后能在该页找到（忽略空白与断词差异）；
3. `kind=figure/table` 时，`label` 必须存在于 `paper.json.figures/tables`，且对应图片非空。

## 常见错法与后果

| 错法 | 后果 |
|---|---|
| 用论文印刷页码当 PDF 页 | 断言失败，页码整体偏移 |
| `quote` 里把 `F1` 写成 `f1` | 大小写不匹配 → fail（要改就改正文，不要改引文） |
| 引文写成"…et al. 提出…" | 不是逐字，fail |
| 一个内容页挂 0 条证据 | `validate_plan.py` 直接 fail |
| 图页的 `label` 写"图一" | 与 `paper.json` 的"图 1"不匹配，fail |
| 把示意图标成 `kind=table` | 类型错，评审一眼看到，且 `check_deck` 报不一致 |

## 图页 vs 表页的选择

- 表格解析可靠（单元格对齐、行列数对得上）→ 可以 `type=table`；
- 解析不可靠 → **用表格渲染图放 `figure` 页**，`kind` 仍写 `table`（因为它的确是表），`label` 用原表号，`quote` 用表注。
- 图注跨页时，`page` 写**图所在页**，`quote` 用图注所在页的句子——两者不同页是可以的，但要各写一条证据。

## 与页脚的关系

页脚自动生成为 `来源：图 1 p.3 · 表 2 p.8`。若一页证据超过 3 条，页脚只列前 3 条并在末尾加 `等 N 条`，完整清单始终以 `evidence.json` 为准。
