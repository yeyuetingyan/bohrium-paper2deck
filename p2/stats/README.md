# stats-analysis-recompute

科研数据分析与结果解读：**数字能复算、来源可追溯、前提有检查、结论不越界。**

输入源支持 **SQLite 数据库**（`.db` / `.sqlite` / `.sqlite3`）与 CSV/TSV 文本（含**无表头**原件），
并能识别 **UCI Concrete(1030) / Iris(150, bezdek 变体) / Wine(178)** 快照，如实记录来源与版本。
遇到旧案例的「重复三行占位符」会**如实报告并拒绝据此计算推断统计量**。

## 三步

```bash
python scripts/stats_prep.py --input /input --out /app/work     # 读 task.md + 溯源 + 表头判定 + 体检
#   Agent 写 work/analysis.json（检验 / 效应量 / CI / 假设 / 结论）
python scripts/stats_assemble.py --work /app/work --out /app/output
```

## 输入源自动识别

| 优先级 | 形态 |
|---|---|
| 1 | `case.json` 内嵌 `rows` / `table` |
| 2 | `case.json` 的 `data_file` / `db` / `sqlite` / `database` 指路径 |
| 3 | `.db` / `.sqlite` / `.sqlite3`，或文件头 `SQLite format 3`（**列库内所有表 → 选数据表 → 读列**） |
| 4 | `materials/` 或 `/input` 下的 `.csv` / `.tsv` / `.txt` / `.data` |

另有 `/input/task.md`（同义名 `task.txt` / `requirement.md` / `instructions.md`）会被读取并记
sha256 与命中的约束句式；**没读到就如实记"找过哪里"**。

SQLite 选表：`case.json:table_name` 优先 → 含数值列且行数最多的 → 退化取行数最多的并写明理由。
选了哪张表、用什么理由、库里还有哪些表，全部写进 `plan.json` / `result.json` 的
`provenance.trace`（含库文件 sha256），可复核。

**表头判定**：真实 UCI `iris.data` / `wine.data` 没有表头。本包按整列类型一致性判定，
判为无表头就**保留首行**（150 行不是 149 行），列名用 `column_N`（或来源目录登记的同列宽名），
并把判定依据写进 `notation` / `data_format` / `uncertainties`。

## 产物

| 文件 | 内容 |
|---|---|
| `analysis.md` | 来源行 + 描述统计表 + 前提检查 + **P 值口径** + 假设门禁 + 结论表述 |
| `results-table.csv` | 分组描述统计（n/均值/标准差/中位数/四分位/极值） |
| `recompute.json` | **复算明细**：统计量 / **P 值** / 效应量 / CI 的报告值 vs 复算值 + SQLite 库表列 |
| `result.json` | 结果 + **真正填好的合同字段**（与规范根键同名也不覆盖）+ `provenance` + `notation` + `task` + `assumption_gate` + `rubric_coverage` |
| `verification.json` | 逐条核验明细与合同字段填充报告 |
| `report.md` | 核验报告（状态 + 不确定性） |

## 核验项

硬伤（`blocked` + rc2）：`analysis_present`、`test_valid`、`statistic_recomputes`、
`recompute_source_independent`、`recompute_covers_all_tests`、**`p_value_recomputes`**、
**`assumption_gate`**、**`single_member_group_handled`**、`effect_size_present`、
`ci_present`、`assumptions_checked`、`no_causal_overreach`、`no_forbidden_claims`、
**`contract_fields_present`**、`imputation_not_performed`、`input_not_placeholder`、
`task_md_recorded`、`units_scope_honest`、`source_provenance_recorded`

软伤（`partial`）：`missing_policy_declared`、`multiple_comparison_addressed`、
`p_value_reported`、`contract_fields_resolved`、`secondary_numbers_recomputes`、
`effect_size_name_matches_test`

## 检验 ↔ 分布 ↔ 效应量口径

**别把不同检验的公式互相套**（本项目踩过一次：卡方的 p 用了 t 双侧公式，差 1852 倍）：

| 检验 | P 值分布 | 效应量口径 | 区间口径 |
|---|---|---|---|
| `welch_t` / `student_t` | t **双侧** | Cohen's d | 均值差区间 |
| `mann_whitney_u` | 穷举精确 / 含并列校正的正态近似 | rank-biserial / r | 秩检验无均值差区间 |
| `anova_oneway` | F **上尾** | η² / partial η² / ω² | 多组均值差的同时区间 |
| `chi_square` | 卡方**上尾** Q(df/2, χ²/2) | Cramér's V / φ / OR | 无均值差区间 |
| `pearson_r` | t **双侧** | r / r² | 相关系数区间（Fisher z） |
| `spearman_rho` | t **双侧**（对秩） | ρ / rank-biserial | 相关系数区间 |

## 几个最容易翻车的地方

| 翻车 | 被哪项抓住 |
|---|---|
| 报了个"看起来对"的统计量 | `statistic_recomputes`（用原始数据重算） |
| 报了个"看起来对"的 P 值 | `p_value_recomputes`（P 值也复算） |
| **卡方 P 值套了 t 的公式** | `p_value_recomputes`（卡方是上尾，差 1852 倍那种错） |
| 换个检验名绕过复算 | `recompute_covers_all_tests`（7 种检验全有复算实现） |
| 组内 2 例照样上 t 检验 | `assumption_gate`（门禁真的读 `ok` 的值） |
| **某组只有 1 例** | `single_member_group_handled`（sd 未定义 → 降级；不崩、不留误导性产物） |
| 合同字段用同一坨数据糊住所有字段名 | `contract_fields_present`（**不同语义类**内容重复即判失败；同义字段名不误杀） |
| 合同字段名撞上 `case_id`/`status` 把根字段覆盖掉 | 根键保护（值改放 `contract_field_values`，冲突落盘） |
| 真实无表头文件被静默误读 | 表头判定（不丢首行 + 列名不取数据值 + 进 uncertainties） |
| 没读 `task.md` 却假装读过 | `task_md_recorded`（读到记正文，没读到记"找过哪里"） |
| 把 3 行重复占位符当真实数据算 t 检验 | `input_not_placeholder` |
| 缺失值插补、推断总体 | `imputation_not_performed` |
| 来源没写单位却声称知道单位 | `units_scope_honest` |

## 自检与演示

```bash
python tests/selftest.py --json tests/selftest-report.json   # 103 项
python demos/fail_demo.py                                    # 30 秒抓错演示
```

自检夹具由 `examples/make_fixtures.py` **在运行时**生成（含临时 SQLite 库与无表头文件），
提交包内不含任何数据文件，也不含 `.db` 二进制。

## 修订记录

独立盲验提出的 8 条否决项各自的处置（改了什么 / 为什么这么改 /
哪一处有意收紧 / 哪一处书面驳回）见 [`REVISIONS.md`](REVISIONS.md)。

## 边界

- **P 值不用正态近似兜底**：t / F / 卡方都用分布函数精确求；只有 Mann-Whitney U
  在样本较大时用含并列校正的正态近似（该检验的既定做法，`p_method` 写明）
- **不产图、不选图型**（不含绘图依赖）；合同要图表字段时如实标 missing
- **不做异常值剔除 / 稳健估计 / 离群点检验**，只摆出 min/max/分位数
- **不判断已登记单位对不对**（猜单位等于伪造来源信息），只拦越界声明
- 不做多重插补 / Bootstrap / 混合效应模型
- 不做逐值真值比对（包内不含真值副本）
- 不做领域判断，只保证可复算与前提合规
