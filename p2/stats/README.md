# stats-analysis-recompute

科研数据分析与结果解读：**数字能复算、来源可追溯、前提有检查、结论不越界。**

输入源支持 **SQLite 数据库**（`.db` / `.sqlite` / `.sqlite3`）与 CSV/TSV 文本（含**无表头**原件），
并能识别 **UCI Concrete(1030) / Iris(150, bezdek 变体) / Wine(178)** 快照，如实记录来源与版本。
遇到旧案例的「重复三行占位符」会**如实报告并拒绝据此计算推断统计量**。

## 一条命令（推荐）

```bash
python scripts/run_case.py --input /input --work /app/work --out /app/output
```

等价于下面三步（`run_case.py` 对子进程设置 `PYTHONDONTWRITEBYTECODE=1`）：

```bash
python scripts/stats_prep.py --input /input --out /app/work     # 读 task.md + 溯源 + 表头判定 + 体检
python scripts/auto_analyze.py --work /app/work                # 自动生成 analysis.json（选检验/效应量/CI/假设/结论）
python scripts/stats_assemble.py --work /app/work --out /app/output
```

`auto_analyze.py` 是确定性的：按 `plan.json` 的 n / 缺失 / 偏度提示 / Brown-Forsythe 结果在
`welch_t` / `mann_whitney_u` / `anova_oneway` / `kruskal_wallis` / `pearson_r` / `spearman_rho` /
`descriptive_only` 间选择，并把选择依据写进 `analysis.test_selection`。任务提到多个目标列时
（如 Wine 的 `alcohol` 与 `flavanoids`）逐个生成 `secondary_tests`；任务要求相关性且无分组时
生成 `correlation_scan`。无分组时 `plan.descriptives` 仍给目标列的单变量总体描述（`all`）。
手写或覆盖 `work/analysis.json` 的旧路径仍然完全支持，形态见 `SKILL.md` 与
`templates/analysis_spec.template.json`；规则见 `references/method-selection.md`。

## 输入源自动识别

| 优先级 | 形态 |
|---|---|
| 1 | `case.json` 内嵌 `rows` / `table` |
| 2 | **`case.json` 声明的 `datasets` / `data` / `data_file` / `db` / `sqlite` / `database` 路径**（SQLite 条目的 `table` 作指定表） |
| 3 | `.db` / `.sqlite` / `.sqlite3`，或文件头 `SQLite format 3`（**列库内所有表 → 跳过 notes/readme/provenance 说明表选数据表 → 读列**） |
| 4 | `materials/` 或 `/input` 下的 `.csv` / `.tsv` / `.txt` / `.data`（跳过 readme/task/notes 说明文件） |

另有 `/input/task.md`（同义名 `task.txt` / `requirement.md` / `instructions.md`）会被读取并记
sha256 与命中的约束句式；**没读到就如实记"找过哪里"**。

SQLite 选表：`case.json:table_name` / `data.*.table` 优先 → 跳过 readme/notes/metadata/provenance 等说明表后，
含数值列且行数最多的 → 退化取行数最多的并写明理由。
选了哪张表、用什么理由、库里还有哪些表，全部写进 `plan.json` / `result.json` 的
`provenance.trace`（含库文件 sha256），可复核。

**目标列 / 分组列自动选择**（`plan.column_resolution` 逐项写明来源）：case.json 显式键（
`target/target_column/value_key`、`group_by/group_key/group`，支持中英文与大小写/空格/下划线归一化）最高优先 →
`task`/`task.md` 提及（多个数值列按原文出现顺序）→ 低基数数值编码分组列（如 Wine 的 `class=1/2/3`，
**仅当任务明确写"按…分组/比较…类别"** 时才可当分组列）→ 默认单变量描述。
**任何情况下分组列都不会被默认成目标列**；case 标识兼容 `case_id/caseId/caseID/case_identifier`；
`output_contract` 兼容 dict / list / JSON-Schema `properties`+`required` / `fields` / JSON 字符串。

**表头判定**：真实 UCI `iris.data` / `wine.data` 没有表头。本包按整列类型一致性判定，
判为无表头就**保留首行**（150 行不是 149 行），列名用 `column_N`（或来源目录登记的同列宽名），
并把判定依据写进 `notation` / `data_format` / `uncertainties`。

**边界/脏输入**（R4）：支持 UTF-8/UTF-16（LE/BE，有无 BOM）/GBK(GB18030)/Big5/cp1252 解码并记录
`encoding`；`,` `;` tab `|` 分隔符按列数一致性判定；千分位逗号、逗号小数、欧洲写法、值内单位
（`12 mg` / `12,5 mg` / `12mg/dL` / `12%`）进入数值解析，值内单位记录到
`provenance.units_from_values`（唯一时 `declared_in_values`，多单位 `mixed_in_values`）；
多表头（标题/单位行 + 列名行）与重复列名（`value` / `value_2`）稳定处理且不静默覆盖；
`date`/`datetime`/`日期` 等列可作分组键，自动选目标跳过 `id`/`index` 索引列；
SQLite/无表头/索引宽表等既有分支共用同一套解析并落到统计量。

## 产物

| 文件 | 内容 |
|---|---|
| `analysis.md` | 来源行 + 描述统计表 + 前提检查 + **P 值口径** + 假设门禁 + 重复/异常值/方差齐性/图表摘要 + 方法选择依据 + 多目标/相关扫描 + 结论表述 |
| `results-table.csv` | 分组或单变量总体（`all`）描述统计（n/均值/标准差/中位数/四分位/极值） |
| `cleaned-table.csv` | 分析用清洗表（仅按分析列做完整案例筛选；不改写值、不插补、不去重、不剔除异常值） |
| `figures/*.svg` | 纯标准库确定性 SVG：分组箱线图 + 直方图（附 `chart_choice` 图表选择理由） |
| `recompute.json` | **复算明细**：统计量 / **P 值** / 效应量 / CI 的报告值 vs 复算值 + SQLite 库表列 |
| `result.json` | 结果 + **真正填好的合同字段**（与规范根键同名也不覆盖）+ `sources` + `uncertainty` + `change_records` + `cleaned_table` + `figures` + `chart_choice` + `outlier_scan` + `duplicate_report` + `variance_homogeneity` + `column_resolution` + `provenance` + `notation` + `task` + `assumption_gate` + `rubric_coverage`；自动分析附 `test_selection` / `auto_analysis` / `secondary_tests` / `correlation_scan` |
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
| `kruskal_wallis` | **卡方上尾** Q(df/2, H/2)（含并列校正，df=k−1） | ε²（rank）/ η² | 多组秩和检验无均值差区间 |
| `chi_square` | 卡方**上尾** Q(df/2, χ²/2) | Cramér's V / φ / OR | 无均值差区间 |
| `pearson_r` | t **双侧** | r / r² | 相关系数区间（Fisher z） |
| `spearman_rho` | t **双侧**（对秩） | ρ / rank-biserial | 相关系数区间 |

## 几个最容易翻车的地方

| 翻车 | 被哪项抓住 |
|---|---|
| 报了个"看起来对"的统计量 | `statistic_recomputes`（用原始数据重算） |
| 报了个"看起来对"的 P 值 | `p_value_recomputes`（P 值也复算） |
| **卡方 P 值套了 t 的公式** | `p_value_recomputes`（卡方是上尾，差 1852 倍那种错） |
| 换个检验名绕过复算 | `recompute_covers_all_tests`（8 种推断检验全有复算实现） |
| 组内 2 例照样上 t 检验 | `assumption_gate`（门禁真的读 `ok` 的值） |
| **多组比较但方差不齐还用 ANOVA** | `assumption_gate`（Brown-Forsythe p<0.05 只拦等方差检验；改 `kruskal_wallis` 或 `welch_t`） |
| P 值下溢为 0 被误判 / 报告 P 与复算矛盾 | `p_value_recomputes`（绝对 ≤1e-12 或相对 ≤0.10；0 对 0 通过，0 对 0.05 仍硬伤） |
| 分组列被当成目标列 / 列名大小写空格不一致选不中 | `column_resolution` + 别名归一化；分组列永不默认成目标列 |
| 真实无表头 `.data` 带前导小数点 `.28` 被当非数值 | 数值解析接受 `.28` / `-.5` / `1.`；无表头保留首行 |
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
python tests/selftest.py --json tests/selftest-report.json   # 132 项
python demos/fail_demo.py                                    # 30 秒抓错演示
```

自检夹具由 `examples/make_fixtures.py` **在运行时**生成（含临时 SQLite 库与无表头文件），
提交包内不含任何数据文件，也不含 `.db` 二进制。

## 参考与模板

- `references/method-selection.md`：自动选择检验的规则、相关/多目标/降级路径与边界；
- `references/effect-size-ci.md`：8 种检验的效应量与区间口径；
- `references/input-and-contract.md`：输入源优先级、列选择、合同归一化与产物清单；
- `templates/analysis_spec.template.json`：手写 `analysis.json` 的最小结构模板；
- `templates/report-outline.md`：报告/复核提纲。

## 修订记录

独立盲验提出的 8 条否决项各自的处置（改了什么 / 为什么这么改 /
哪一处有意收紧 / 哪一处书面驳回）见 [`REVISIONS.md`](REVISIONS.md)。

## 边界

- **P 值不用正态近似兜底**：t / F / 卡方（含 Kruskal-Wallis）都用分布函数精确求；只有 Mann-Whitney U
  在样本较大时用含并列校正的正态近似（该检验的既定做法，`p_method` 写明）
- **图表用纯标准库确定性 SVG**（箱线图 / 直方图 + `chart_choice` 选择理由），不依赖 matplotlib，不做交互图
- **异常值只标记不删除**（每列 IQR(1.5) + MAD 修正 z>3.5，行号进 `outlier_scan`），不做剔除/替换/稳健估计
- **重复记录只报告不删除**（`data_quality.duplicate_row_indices`）
- **方差齐性用 Brown-Forsythe**（中位数中心化 Levene，F 分布精确 p）；不做正式 Shapiro-Wilk（避免引入 scipy）
- **不判断已登记单位对不对**（猜单位等于伪造来源信息），只拦越界声明
- **脏值解析边界**：值内单位只做语法解析并记录来源，不换算单位（如 mg→g）；同一列出现多个单位标
  `mixed_in_values` 而不擅自归一；单逗号恰有 3 位小数按千分位（保留旧 `1,234 -> 1234` 语义），
  整数部分为 0 时按小数（`0,125 -> 0.125`）；不确定的残余文本不猜
- 不做多重插补 / Bootstrap / 混合效应模型；自动分析不做跨目标多重比较校正，也不做领域判断
- **自动分析是可复核的确定性默认值**：选择依据落盘在 `test_selection`；它不替代研究者对研究设计/指标合理性的判断
- 不做逐值真值比对（包内不含真值副本）
- 不做领域判断，只保证可复算与前提合规
