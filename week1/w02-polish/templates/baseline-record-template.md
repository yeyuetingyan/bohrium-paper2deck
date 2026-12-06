# 对照实验记录模板

把这张表复制成 `tests/baseline-report.json`（或先填 Markdown 再转 JSON）。字段与 `docs/BASELINE_PROTOCOL.md` 第 5 节一致，`scripts/compare_baseline.py` 能直接吃产物目录给出判定。

## JSON 骨架

```json
{
  "schema": "paper-polish-baseline/1.0",
  "protocol": {
    "same_input": true,
    "same_glossary": true,
    "same_budget": true,
    "budget": {"model": "<模型名>", "max_requests": 64, "max_wall_time_s": 900, "max_tokens": 16384},
    "same_criterion": true,
    "blind": true,
    "raters": 2,
    "repeats": 3,
    "aggregate": "median"
  },
  "cases": [
    {
      "case_id": "synth-polish-0001",
      "style": "journal-article",
      "runs": [
        {"group": "skill", "run": 1,
         "metrics": {"protected_preserved_rate": 1.0, "term_unified_rate": 1.0,
                     "unexplained_changes": 0, "issues_high": 0, "issues_medium": 0,
                     "similarity": 0.937, "edits": 14, "edits_with_reason": 14},
         "human": {"grammar": 5, "terminology": 5, "semantics": 5, "register": 4,
                   "manual_fix_items": 2, "rounds": 1}},
        {"group": "baseline", "run": 1,
         "metrics": {"protected_preserved_rate": 0.81, "term_unified_rate": 0.60,
                     "unexplained_changes": 7, "issues_high": 5, "issues_medium": 9,
                     "similarity": 0.742, "edits": 3, "edits_with_reason": 1},
         "human": {"grammar": 4, "terminology": 2, "semantics": 3, "register": 3,
                   "manual_fix_items": 11, "rounds": 3}}
      ]
    }
  ],
  "verdict": {"gain_verified": true, "reason": "protected rate 严格更高；硬错误少 11 条；术语一致率不降"}
}
```

## 填表纪律

1. **每个案例每组 3 次**，写全 3 条 run 再取中位数；只写最好的一次属选择性报告。
2. **判负也要写**：若某案例 Skill 组反而更差，如实记录并在 `verdict.reason` 里说明原因（例如该案例原文已是终稿、无需改动）。
3. **`blind` 与 `raters` 必须填真值**：没盲评就写 `false`，不要为了好看写 `true`。
4. **`manual_fix_items` 与 `rounds` 是效率增益的唯一直接证据**，不能省略。
5. 产物目录保留（`out_skill/`、`out_baseline/`），让评审能 `python scripts/compare_baseline.py out_skill out_baseline` 复算。

## 记录表（人读版）

| case | group | run | protected | term | unexplained | high | medium | similarity | 人工返修 | 轮次 |
|---|---|---|---|---|---|---|---|---|---|---|
| synth-polish-0001 | skill | 1 | 1.00 | 1.00 | 0 | 0 | 0 | 0.937 | 2 | 1 |
| synth-polish-0001 | baseline | 1 | 0.81 | 0.60 | 7 | 5 | 9 | 0.742 | 11 | 3 |

判据回顾（预先登记，不许事后改）：

> Skill 组 `protected_preserved_rate` 严格更高，**或** 硬错误（high+medium）不升且至少少 2 条；且 `term_unified_rate` 不低于基线 → 增益成立。
