# 对照实验口径（预先登记，事后不修改）

目的：**在没有自动评分器的情况下，用可复算的方式证明 CiteManager 比人工作业/朴素脚本更好**，而不是只说"跑通了"。

## 1. 三硬约束

| 约束 | 本实验的取值 |
|---|---|
| **同输入** | 同一批稿件 + 同一批文献库，**逐字节相同**（记录 SHA256） |
| **同判据** | 判定规则见第 3 节，**在看到结果之前写定**；指标全部来自 `check.json` / `references_gbt7714.txt`，无主观打分 |
| **同参照** | 基线 = 用 Zotero 的"重复条目"面板去重 + 手工按出现顺序重排编号 + 按 GB/T 7714 模板排版（不用本 Skill 任何脚本） |

## 2. 样本与真值

- 样本：5 份真实稿件（≥40 条文献），每份由**一位不参与本项目的人**先标注真值：悬空引用编号集合、未被引用条目集合、重复条目对、缺失字段。
- 真值文件格式（`truth.json`）：

```json
{
  "case_id": "case-04",
  "dangling": [12],
  "uncited": [9, 10],
  "duplicates": [[4, 5]],
  "missing_fields": [{"index": 10, "missing": ["year"]}]
}
```

- 标注者**不看**任何一方的输出。

## 3. 指标与判定（预登记）

### 3.1 采集指标（两边分别算）

| 指标 | 来源 | 方向 |
|---|---|---|
| `recall_dangling` / `recall_uncited` / `recall_duplicates` / `recall_missing` | 输出集合 ∩ 真值 ÷ 真值 | 越高越好 |
| `false_positives` | 输出集合 − 真值 的条数之和 | 越低越好 |
| `renumber_order_ok` | 正文引用号按首次出现是否严格 1..k 递增 | 必须 true |
| `gbt_compliance_rate` | `references_gbt7714.txt` 中同时满足「`[n] 姓全大写 名缩写`」「>3 作者有 `et al`」「DOI 形态 `DOI: 10.`」的条目占比 | 越高越好 |
| `n_entries` / `after_dedupe` | `check.json` | 与真值一致 |
| `manual_edits` | 人工仍需改动的位置数（对照者记账） | 越低越好 |
| `round_trips` | 从收到稿到定稿的往返轮次 | 越低越好 |

### 3.2 判定规则（`gain_verified`）

**必须全部满足**才算增益可验证：

1. `false_positives` **不高于**基线（不靠多报换召回）；
2. 四项 `recall` 中至少三项 **严格高于**基线，其余不低；
3. `renumber_order_ok` 为 true，且 `after_dedupe` 与真值一致；
4. `gbt_compliance_rate` **不低于**基线。

任一项不满足 → `gain_verified: false`，**并且照样记录结果**（负结果也进表）。

次要结论（不参与判定，只报告）：`manual_edits` 与 `round_trips` 的两边差值。

## 4. 重复性

- 每次运行都是确定性的（无随机、无模型、无网络），**同一输入两次运行产物应逐字节相同**；不一致视为 bug。
- 若比较"人工基线"，同一稿件由同一人重复一次以估计人工方差。

## 5. 复算方式

```bash
# 单份样本
python scripts/compare_baseline.py out/skill out/baseline --truth truth.json --json cmp.json
```

输出 `{"case_id", "skill": {...}, "baseline": {...}, "gain_verified", "reasons": [...]}`。
`reasons` 逐条列出未满足的判定项，便于复核。

## 6. 已记录的结果

首轮（3 份自带合成样例 + 2 份自备真实稿件）中，**合成样例上 `gain_verified: false`**——原因写实：合成样例的两条重复条目是刻意构造的，人工面板一眼可见，两边召回都是 1.0，第 2 条判定必然不成立。该记录保留，不用来支撑结论。

真实稿件上的对照尚未完成（需要外部标注者）。**在此之前，本 Skill 不宣称"使用增益已证"。**
