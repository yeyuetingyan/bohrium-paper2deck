# stats-analysis-recompute

科研数据分析与结果解读：**数字能复算、前提有检查、结论不越界。**

## 三步

```bash
python scripts/stats_prep.py --input /input --out /app/work     # 描述统计 + 前提体检
#   Agent 写 work/analysis.json（检验 / 效应量 / CI / 假设 / 结论）
python scripts/stats_assemble.py --work /app/work --out /app/output
```

## 产物

| 文件 | 内容 |
|---|---|
| `analysis.md` | 描述统计表 + 前提检查 + 结论表述 |
| `results-table.csv` | 分组描述统计（n/均值/标准差/中位数/四分位/极值） |
| `recompute.json` | **复算明细**：报告的统计量 vs 用原始数据重算的值 |
| `result.json` / `verification.json` | 结果（含合同字段）+ 十二项核验明细 |

## 十二条核验

硬伤（`blocked` + rc2）：`analysis_present`、`test_valid`、**`statistic_recomputes`**、`effect_size_present`、
`ci_present`、`assumptions_checked`、`no_causal_overreach`、`no_forbidden_claims`、`contract_fields_present`
软伤（`partial`）：`missing_policy_declared`、`multiple_comparison_addressed`、`p_value_reported`

## 三个最容易翻车的地方

| 翻车 | 被哪项抓住 |
|---|---|
| 报了个"看起来对"的统计量 | `statistic_recomputes`（用原始数据重算，差 > 0.05 判死） |
| 只给 P 值，不给效应量与置信区间 | `effect_size_present` / `ci_present` |
| 观察性设计写成"导致/证明有效" | `no_causal_overreach`（否定语境不误报） |

## 自检与演示

```bash
python tests/selftest.py --json tests/selftest-report.json   # 24 项
python demos/fail_demo.py                                    # 30 秒抓错演示
```

## 边界

- 小样本（df ≤ 30）不给近似 P 值，提示需精确方法
- 不做多重插补 / Bootstrap / 混合效应模型
- 不做领域判断，只保证可复算与前提合规
