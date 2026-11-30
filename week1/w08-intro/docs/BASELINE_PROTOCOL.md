# 积分口径：什么时候能说"这篇引言比基线好"

生态与增益那几栏考的不是"跑通了"，而是**有没有可复核的对照**。这份文档把口径先登记下来，
再跑对照；事后按这个口径算，不允许为了好看改判据。

## 一、三硬约束

| 约束 | 要求 | 违反的后果 |
|---|---|---|
| 同输入 | 两边用同一份 `material` 与同一份 `case.json` | 不是对照，是两次不同的任务 |
| 同版本 | 两边用同一版 `intro_prep.py` / `intro_assemble.py`（脚本自带版本号） | 差异可能来自代码而不是写法 |
| 同判据 | 两边都跑 `intro_assemble.py` + `answer_contract.py`，取同一批指标 | 拿不可比的数字下结论 |

## 二、指标（都取自产物，不是自述）

主指标来自 `check.json.metrics`：

| 指标 | 含义 | 方向 |
|---|---|---|
| `evidence_verified_rate` | 论断证据能在材料里逐字找到的比例 | 越高越好 |
| `citations_resolved_rate` | 正文引用能落到 `citation_map` 的比例 | 越高越好 |
| `sections_present` / `sections_expected` | 引言四节齐备度 | 越高越好 |
| `groups_with_comparison` | 有对照关系的分组数 | 越高越好 |
| `gaps_with_source` | gap 能指出材料缺口的条数 | 越高越好 |
| `claims_orphan` | 无证据的论断条数 | 越低越好 |
| `issues_high` / `issues_medium` | 高/中级问题条数 | 越低越好 |

## 三、判定

设 A = 本 Skill 产出，B = 基线（同一材料，人工/朴素提示产出的引言）：

- **增益成立**：`evidence_verified_rate(A) > (B)`，或 `evidence_verified_rate` 不降且
  `claims_orphan + issues_high + issues_medium` 至少少 2 条；
- **打平**：主指标差在 ±2% 内且问题条数差 ≤1；
- **判负**：主指标更低或问题更多。

判负也要写进报告——只报赢的对照不算对照。

## 四、重复与记录

- 每个案例跑 **3 次**，取中位数；单次结果与中位数一起写；
- 每次运行的产物留在 `bench/runs/<case>/<n>/`，含 `check.json` 与 `result.json`；
- 汇总写 `bench/RESULTS.md`：案例、次数、各指标、结论、以及这一轮改了什么。

## 五、复算

```bash
python scripts/compare_baseline.py <skill_out> <baseline_out> [--json out.json] [--truth truth.json]
```

不需要 GPU、不需要网络；输入是两边的产物目录。没有真值时脚本拒绝自证增益
（输出 `gain_verified: false`，理由是"未提供 --truth"）。
