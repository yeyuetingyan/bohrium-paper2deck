---
name: stats-analysis-recompute
description: 科研数据分析与结果解读——从数据算描述统计、先做前提体检（组内 n / 缺失 / 正态性提示）、选检验并报告统计量、P 值、效应量与置信区间，用原始数据复算核验报告的数字，并阻止非随机设计写因果结论。当任务要求"统计分析与结果解读""数据处理与统计""报告统计结果""复算核验"时使用。
---

# stats-analysis-recompute

## 四条硬规矩（先读）

1. **每个数字都要能复算**：校验脚本会用 `work/data.json` 重算 Welch t 统计量，与报告值差 > 0.05 判硬伤。
2. **先体检再检验**：组内 n、缺失率、正态性提示必须逐项检查；不过就换非参数或只做描述。
3. **不许缺件**：只报 P 值不给效应量、不给置信区间 → 硬伤（`effect_size_present` / `ci_present`）。
4. **结论不许超出设计**：非随机/观察性设计写"导致/证明有效"→ 硬伤（`no_causal_overreach`）。

## 何时触发

- 拿到实验数据要出统计分析与结果段
- 需要把"这个 P 值怎么来的"交代清楚（可复算）
- 审稿人质疑统计口径，要重新核对

## 输入

- `/input/case.json`（含 `output_contract`、可选 `design` / `group_key` / `value_key`）
- `materials/data.csv`（或 `case.json` 内嵌 `table` / `rows`）
- 分析要求（`task.md`）

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/stats_prep.py`

```bash
python scripts/stats_prep.py --input /input --out /app/work
```

产出 `work/plan.json`：数据结构（列 / 行 / 每列缺失数）、**分组描述统计**（n / 均值 / 标准差 / 中位数 / 四分位）、前提体检（`min_group_n` / `missing_rate` / `normality_hint`）、候选检验清单；`work/data.json` 保留逐行数据供复算。

### 第 2 步：Agent 写 `work/analysis.json`

```json
{
  "missing_policy": "complete_case",
  "test": {"name": "welch_t", "groups": ["intervention", "control"], "alpha": 0.05,
           "statistic": 5.8069, "p_value": 0.0000022,
           "effect_size": {"name": "cohens_d", "value": 1.8363},
           "ci": {"level": 0.95, "low": 0.363, "high": 0.754},
           "multiple_comparison": {"corrected": false, "method": "none", "note": "单一主要终点"}},
  "assumptions": [{"name": "min_group_n", "ok": true, "note": "两组各 20 例"},
                  {"name": "missing_rate", "ok": true, "note": "1/41 缺失，按 complete_case 处理"},
                  {"name": "normality_hint", "ok": true, "note": "偏度 < 1"}],
  "conclusion": "干预组血糖下降幅度高于对照组（观察性设计，属关联性证据）"
}
```

- `test.name` 取 `welch_t / student_t / mann_whitney_u / anova_oneway / chi_square / pearson_r / spearman_rho / descriptive_only`
- `missing_policy` 取 `complete_case / pairwise / listwise / none`
- **置信区间只能由原始数据算**，不能从 P 值反推

### 第 3 步：`scripts/stats_assemble.py`

```bash
python scripts/stats_assemble.py --work /app/work --out /app/output
```

产出 `result.json`（合同字段在根上）、`analysis.md`、`results-table.csv`、`recompute.json`、`report.md`、`verification.json`。

## Validation（十二项，脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `analysis_present` | 有检验或描述统计 | 硬 |
| `test_valid` | 检验名在受控词表内 | 硬 |
| `statistic_recomputes` | 用 `data.json` 复算 Welch t，与报告值差 ≤ 0.05 | 硬 |
| `effect_size_present` | 报告效应量 | 硬 |
| `ci_present` | 报告置信区间 | 硬 |
| `assumptions_checked` | 组内 n 与缺失率都检查过 | 硬 |
| `no_causal_overreach` | 非随机设计不出现因果词（**否定语境跳过**） | 硬 |
| `no_forbidden_claims` | 不冒称"已完成全部统计 / 数据完整无缺失" | 硬 |
| `contract_fields_present` | 合同字段齐全 | 硬 |
| `missing_policy_declared` | 有缺失时必须声明策略（策略非法 → 硬伤） | 软 |
| `multiple_comparison_addressed` | 说明是否校正 | 软 |
| `p_value_reported` | 报告 P 值（或明确只做描述） | 软 |

## 两个状态怎么读

- `status = ok`：十二项全过
- `status = partial`：无硬伤但有软伤（缺缺失策略 / 缺多重比较说明）
- `status = blocked` + 退出码 2：出现硬伤 → 不要交

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_data`（rc2） | 缺 `materials/data.csv` 或 `case.json` 里的 `table`/`rows` |
| `statistic_recomputes` 失败 | 报告值必须来自实际数据；不要"手估"统计量 |
| `assumptions_checked` 失败 | 补 `min_group_n` 与 `missing_rate` 两条假设检查 |
| `no_causal_overreach` 失败 | 非随机设计改写成"与…相关""观察到差异" |
| 组内 n < 5 | 改 `mann_whitney_u` 或只做描述统计（`descriptive_only`） |
| P 值显著但效应量小 | 在结论里同时给出效应量，不要把显著性当重要性 |

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
python demos/fail_demo.py
```

24 项断言真跑「读数据 → 体检 → 出分析 → 复算核验」，含 10 组"故意做错"的分析（检验名越界 / 统计量不符 / 缺效应量 / 缺 CI / 未体检 / 因果越界 / 诚实否认不误报 / 冒称统计完成 / 缺缺失策略 / 缺多重比较说明）与 2 条降级路径。

## 预算与边界

- 预处理与核验是纯脚本（仅标准库 + numpy），Agent 只写一遍分析；3 个案例不需要 64 次请求。
- **小样本的 P 值用正态近似**：自由度 ≤ 30 时不给 P 值并提示需精确方法（`p_note`）。
- 不做多重插补、不做 Bootstrap、不做混合效应模型；这些需要额外依赖。
- 不做领域判断（该测什么、指标是否合理），只保证数字可复算、前提有检查、结论不越界。
