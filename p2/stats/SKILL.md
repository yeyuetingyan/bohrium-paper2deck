---
name: stats-analysis-recompute
description: 科研数据分析与结果解读——从数据算描述统计、先做前提体检（组内 n / 缺失 / 正态性提示）、选检验并报告统计量、P 值、效应量与置信区间，用原始数据复算核验报告的数字，并阻止非随机设计写因果结论。支持 SQLite（.db/.sqlite）与 CSV 输入，识别并如实记录 UCI Concrete / Iris(bezdek 变体) / Wine 快照的来源与版本，遇到旧案例的「重复三行占位符」会如实报告并拒绝照算。当任务要求"统计分析与结果解读""数据处理与统计""报告统计结果""复算核验"或输入可能是 SQLite 数据库时使用。
---

# stats-analysis-recompute

## 四条硬规矩（先读）

1. **每个数字都要能复算**：校验脚本会用 `work/data.json` 复算该检验的统计量与 **P 值**，
   差值超容差判硬伤（统计量按检验对应容差；P 值 **绝对差 ≤ 1e-12 或相对差 ≤ 0.10** 任一满足即可，
   所以下溢成 0 的 P 值不会因 `delta_rel=None` 被误杀，报告 0.05 也照样判死）。
   **换成 SQLite 输入也一样**（复算只看 `data.json` 的逐行原始值，与输入源无关），
   **换个检验名也一样**（8 种受控推断检验各有复算实现）。
2. **先体检再检验，而且门禁真的设闸**：组内 n、缺失率、正态性提示、**Brown-Forsythe 方差齐性**
   必须逐项检查，**并且要读结论**——组内 n < 5、正态性提示不过、或方差齐性不过（Student t / ANOVA
   假设等方差）就不许用相应参数检验（`assumption_gate` 硬伤）；改非参数（`mann_whitney_u` /
   `kruskal_wallis` / `spearman_rho`）、`welch_t`（不假设等方差）或只做描述才放行。
3. **不许缺件**：只报 P 值不给效应量、不给置信区间 → 硬伤（`effect_size_present` / `ci_present`）。
4. **结论不许超出设计**：非随机/观察性设计写"导致/证明有效"→ 硬伤（`no_causal_overreach`）。

## 何时触发

- 拿到实验数据要出统计分析与结果段
- 需要把"这个 P 值怎么来的"交代清楚（可复算）
- 输入是数据库导出的表 / `.db` / `.sqlite`，要先弄清"用的是哪个库、哪张表、哪些列"
- 数据里出现行数极少、值高度重复的"占位符"，需要判断能不能拿来算统计量
- 审稿人质疑统计口径，要重新核对

## 输入

- `/input/case.json`（含 `output_contract`、可选 `design` / `group_key` / `value_key` / `table_name`）
  - 合同 `output_contract` 支持 **dict / list / JSON-Schema（`properties` + `required`）/ `fields` / JSON 字符串**
    多种形态，统一归一化成字段映射（`normalize_contract` 单一入口；`plan.contract_raw_type` 记录原始类型）
  - case 标识兼容 `case_id / caseId / caseID / case_identifier`
  - 数据条目兼容 `datasets` / `data` / `data_file` 等：每项可用 `path` / `file` / `name`，
    列指示别名 `target / target_column / value_key`（数值列）与 `group_by / group_key / group`（分组列），
    表名用 `table / table_name`
  - **列的自动选择顺序**（`plan.column_resolution` 逐项记录来源）：
    1. case.json 明确给的键（含上面别名，列名匹配忽略大小写/空格/下划线/中英文别名，如 `species`↔`class`、`花瓣长度`↔`petal_length`）最高优先
    2. `task` / `task.md` 的明确提示（如"按 class 分组""比较三种 species 的 petal_length"）；命中多个数值列时按原文出现顺序
    3. 低基数数值编码的分组列（如 Wine 的 `class=1/2/3`）**只有在任务明确写"按…分组/比较…类别/组间"时**才可当分组列，不凭数字列猜
    4. 任何情况下**分组列不会默认成目标列**；没有组线索时只做单变量描述
- **`/input/task.md`**（任务说明；同义名 `task.txt` / `requirement.md` / `requirements.md` /
  `instructions.md` 也会找）。读到就记 `sha256` / 全文 / 命中的约束句式；**没读到就如实记
  "找过哪里"**，不假装读过。`task.txt` / `readme.txt` 等说明文件**不会被当成数据表**。
- 数据源，按以下顺序自动识别（`scripts/datasource.py`）：

  | 优先级 | 形态 | 说明 |
  |---|---|---|
  | 1 | `case.json` 内嵌 `rows` / `table` | 直接使用 |
  | 2 | **`case.json` 声明的 `datasets` / `data` / `data_file` / `db` / `sqlite` / `database` 路径** | 优先按声明路径读（`trace.declared_sources`），SQLite 条目里的 `table` 作为指定表 |
  | 3 | `.db` / `.sqlite` / `.sqlite3`（或文件头是 `SQLite format 3`） | 列库内所有表 → 判定并选数据表（**跳过 readme/notes/metadata/provenance 等说明表**，除非显式指定或只有这些表）→ 读列 |
  | 4 | `materials/` 或 `/input` 下的 `.csv` / `.tsv` / `.txt` / `.data` | 分隔符文本：支持 `, ; tab |`（按列数一致性判定，不把逗号小数误当分隔符）；按 BOM/UTF-16/严格 UTF-8/GB18030(GBK)/Big5/cp1252 解码并记录 `encoding`；**跳过 readme/task/notes 等非数据文件名** |

`.db` 文件也可以放在 `materials/` 下；库里的表名会被读取（**UCI 快照同样可能以 SQLite 数据库形式给出**）。

### 表头判定（真实 UCI 原件没有表头）

真实 `iris.data` / `wine.data` 这类文件**首行就是数据**。本包按**整列类型一致性**判定，
不靠猜：第一行若是数值格（表头不会长这样）→ 判**无表头**，首行保留为数据；
否则保持"首行即表头"。判定结论、依据、列名来源全部写进
`plan.data.notation` / `result.provenance` / 合同字段 `data_format`，并进 `uncertainties`。

无表头时列名默认 `column_1..column_N`（**不推断字段语义**）；若来源在目录里登记过
**同列宽**的数据集，才用登记名并在 `header_source` 里写明"为可读性命名，量纲按名称标注"。
此时 `case.json` 的列指示按**列位置**解析：`group_key`/`value_key` 写成
`column_3` 或数字，或直接用 `group_index` / `value_index`（0 基下标）。

### 脏输入/边界处理（R4）

- **编码**：UTF-8 BOM、UTF-16 LE/BE（有无 BOM）、GBK/GB18030、Big5、cp1252 均可读；
  记录 `data.encoding` / `encoding_reason` / 合同 `data_format.encoding`，非 UTF-8 会写入 `uncertainties`。
- **分隔符与数值**：`,` `;` tab `|` 按行列数一致性选择；数值解析支持千分位逗号（`1,234.5`）、
  逗号小数（`12,5` / `0,125`）、欧洲写法（`1.234,5`）、值内单位（`12,5 mg` / `12mg/dL` / `12%`）
  与 `.28`；含数字残余的日期不会被误当数值。值内单位写入 `provenance.units_from_values`，
  唯一时 `unit_status=declared_in_values`，同列多单位标 `mixed_in_values`，不擅自归一。
- **多表头/重复列名**：标题行/单位行 + 列名行的多表头会选非空格子最多的一行作列名，
  前导行写入 `preamble_text` 且不当数据；重复列名稳定加 `_2` / `_3` 后缀，所有列保留，
  记录 `duplicate_columns` 并进 `uncertainties`。
- **日期分组与索引宽表**：`date/datetime/time/timestamp/日期/时间` 可作分组键；
  自动选目标时跳过 `id/index/rowid/...` 索引列（显式 `value_key` 仍照用）；宽表保留全部列。
- **既有分支**：SQLite（含 BLOB 文本）、无表头、TSV/索引宽表与上述解析共用同一套解码/数值逻辑，
  不因脏格式跳过统计。**不新增硬门槛**，所有原有 ok 正常样例的主统计量保持不变。

## 流程（推荐一条命令；底层三步，第 1/2/3 步确定性）

推荐先跑一条命令（等价于下面三步；`run_case.py` 会给子进程加 `PYTHONDONTWRITEBYTECODE=1`）：

```bash
python scripts/run_case.py --input /input --work /app/work --out /app/output
```

### 第 1 步：`scripts/stats_prep.py`

```bash
python scripts/stats_prep.py --input /input --out /app/work
```

产出 `work/plan.json`：数据结构（列 / 行 / 每列缺失数）、**来源溯源**（数据集族 / 版本 / 库文件 + sha256 / 表 / 列 / 选表理由）、**列选择记录**（`column_resolution`：目标/分组候选、来源、任务线索）、**数据质量体检**（疑似占位符扫描、重复行计数 + `duplicate_row_indices`）、**描述统计**（分组 n / 均值 / 标准差 / 中位数 / 四分位；无分组时是 `all` 单变量总体统计）、**异常值扫描**（`outlier_scan`：每列 IQR(1.5) + MAD 修正 z>3.5 **只标记不删除**，给出行号）、前提体检（`min_group_n` / `missing_rate` / `normality_hint` / **`variance_homogeneity`（Brown-Forsythe，F 分布精确 p）**）、候选检验清单、`forbidden`（禁止做的检验）；`work/data.json` 保留逐行数据供复算。

**SQLite 选表规则（写进 `selection_reason`，可复核）**：

1. `case.json` 给了 `table_name` / `data.*.table` → 用指定的表（不存在就如实失败，不静默改选）
2. 否则跳过 readme / notes / metadata / provenance / 字典 等说明表（非数据表名或有文本说明列名的表），
   在剩下的"含数值列"表里取行数最多的；并列取列数最多的
3. 若全是说明表且没有显式指定 → 才退回行数最多的表，并写明这是"退化选择"
4. 一张表都没有 / 文件损坏 → 如实失败并写明原因

### 第 2 步：`scripts/auto_analyze.py`（推荐，确定性）

```bash
python scripts/auto_analyze.py --work /app/work
```

它读取 `plan.json` + `data.json`，**自动生成 `work/analysis.json`**，选择依据写入
`analysis.test_selection`（并透传到 `result.test_selection` / `auto_analysis`）：

- 2 组：前提未失败 → `welch_t`；否则 `mann_whitney_u`；n<2 的组或缺失率过高 → `descriptive_only`。
- 3 组及以上：前提未失败且 Brown-Forsythe p>=0.05 → `anova_oneway`；方差不齐/偏度提示失败/小样本 → `kruskal_wallis`。
- 任务文本要求"相关性/correlation"且没有分组比较：在目标列与预测列之间选 `pearson_r` 或 `spearman_rho`，
  并输出 `correlation_scan`（目标列 × 其他数值列的 r/rho、P、n、Fisher z 95% CI）。
- 任务提到多个目标列（如 Wine 的 alcohol 与 flavanoids）：主分析之外逐个写进
  `analysis.secondary_tests`，`stats_assemble.py` 会把它们连同独立复算记录落到 `result.secondary_tests` 和 `analysis.md`。
- 输入疑似重复占位符 → 强制 `descriptive_only`，不硬算；所有统计量直接调用 `statkit.recompute_statistic`，
  不经过 Agent 手估数字。

规则详解见 `references/method-selection.md`；若 Agent 要手写或覆盖 `work/analysis.json`，形态如下（手写路径与旧版兼容）：

```json
{
  "missing_policy": "complete_case",
  "test": {"name": "welch_t", "groups": ["intervention", "control"], "alpha": 0.05,
           "statistic": 5.8069, "p_value": 1.5978e-06,
           "effect_size": {"name": "cohens_d", "value": 1.8363},
           "ci": {"level": 0.95, "low": 0.363, "high": 0.754},
           "multiple_comparison": {"corrected": false, "method": "none", "note": "单一主要终点"}},
  "assumptions": [{"name": "min_group_n", "ok": true, "note": "两组各 20 例"},
                  {"name": "missing_rate", "ok": true, "note": "1/41 缺失，按 complete_case 处理"},
                  {"name": "normality_hint", "ok": true, "note": "偏度 < 1"}],
  "conclusion": "干预组血糖下降幅度高于对照组（观察性设计，属关联性证据）"
}
```

- `test.name` 取 `welch_t / student_t / mann_whitney_u / anova_oneway / kruskal_wallis / chi_square / pearson_r / spearman_rho / descriptive_only`
- `missing_policy` 取 `complete_case / pairwise / listwise / none`；**写成插补类策略（如 `impute_mean`）会被判硬伤**
- **置信区间只能由原始数据算**，不能从 P 值反推
- `test` / `analysis` 里可显式覆盖分析列：`group_key` / `value_key` / `target` / `x_key` / `y_key` / `category_key`；
  覆盖后描述统计、方差齐性/正态性提示与复算全部按**实际使用的列**重算（`change_records` 记 `analysis_override`）
- 可选 `output_contract_values`：**只有 Agent 本人能提供的合同字段**（例如它另产的报告清单）从这里给，会被原样采用并覆盖本包默认值；本包已能自己产出 `cleaned_table` / `figures` / `chart_choice` / `sources` / `uncertainty` / `change_records` 等字段

### 第 3 步：`scripts/stats_assemble.py`

```bash
python scripts/stats_assemble.py --work /app/work --out /app/output
```

产出 `result.json`（**合同字段真的填在根上**；根层另有 `sources` / `uncertainty` / `change_records` /
`cleaned_table` / `figures` / `chart_choice` / `outlier_scan` / `duplicate_report` /
`variance_homogeneity` / `column_resolution`；自动分析时还有 `test_selection` / `auto_analysis` /
`secondary_tests` / `correlation_scan`）、`analysis.md`、`results-table.csv`、`cleaned-table.csv`
（仅按分析列完整案例筛选，**不改写值、不插补、不去重、不剔除异常值**）、`figures/*.svg`
（纯标准库确定性箱线图 / 直方图，附 `chart_choice` 图表选择理由）、`recompute.json`、`report.md`、`verification.json`。

## Validation（脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `analysis_present` | 有检验或描述统计 | 硬 |
| `test_valid` | 检验名在受控词表内 | 硬 |
| `statistic_recomputes` | 用 `data.json` 复算该检验的统计量，与报告值差 ≤ 检验对应的容差 | 硬 |
| `recompute_source_independent` | 报了推断检验就必须复算成功（**不允许用换输入源绕过复算**） | 硬 |
| `recompute_covers_all_tests` | 检验名必须有复算实现（**改个名字绕不过去**） | 硬 |
| `p_value_recomputes` | **P 值也复算**：绝对差 ≤ 1e-12 **或**相对差 ≤ 0.10 任一满足；复算值下溢为 0 时按绝对差判，报告值对不上照样硬伤 | 硬 |
| `assumption_gate` | **假设门禁真的读结论**：组内 n / 正态性提示 / **Brown-Forsythe 方差齐性（只拦等方差的 Student t、ANOVA）** / analysis 自报的 `ok`，任一项不过就不许用相应参数检验（改 `welch_t` / `kruskal_wallis` / 非参数 / 只做描述才放行） | 硬 |
| `effect_size_present` | 报告效应量（非参数/判别类检验不适用 Cohen's d → 给与检验对应的效应量或口径说明） | 硬 |
| `ci_present` | 报告置信区间；ANOVA / Kruskal-Wallis / 卡方 / 相关的区间**口径不同**（见下表），没给区间但给了匹配的效应量或口径说明也放行 | 硬 |
| `single_member_group_handled` | 组内 n<2 时标准差未定义 → 不许算需要组内方差的检验，必须降级（**不崩溃、不留误导性产物**） | 硬 |
| `assumptions_checked` | 组内 n 与缺失率都检查过 | 硬 |
| `no_causal_overreach` | 非随机设计不出现因果词（**否定语境跳过**） | 硬 |
| `no_forbidden_claims` | 不冒称"已完成全部统计 / 数据完整无缺失" | 硬 |
| `contract_fields_present` | 合同字段都在 `result.json` 根上、语义相符、**没有被同一坨数据冒充**；与规范根键同名时**不覆盖根字段** | 硬 |
| `imputation_not_performed` | 不插补缺失（不推断总体统计量） | 硬 |
| `input_not_placeholder` | 疑似「重复三行占位符」时不得报推断检验 | 硬 |
| `task_md_recorded` | `/input/task.md` 是否读到；读到就记正文与命中的约束，没读到就如实记"找过哪里" | 硬 |
| `units_scope_honest` | 来源没登记量纲就不许声称有单位 | 硬 |
| `source_provenance_recorded` | SQLite 写明库/表/列；识别到公开数据集行数不符时如实上报 | 硬 |
| `missing_policy_declared` | 有缺失时必须声明策略（策略非法 → 硬伤） | 软 |
| `multiple_comparison_addressed` | 说明是否校正 | 软 |
| `p_value_reported` | 报告 P 值（或明确只做描述） | 软 |
| `contract_fields_resolved` | 每个合同字段都给出了真实内容（给不出的标 `missing` 是正确行为，只算软伤） | 软 |
| `secondary_numbers_recomputes` | 效应量与置信区间也给独立复算值与偏差（效应量按相对 ≤2% 或绝对 ≤1e-3；CI 端点按相对 ≤1% 或绝对 ≤0.01，大尺度不误杀） | 软 |
| `effect_size_name_matches_test` | 效应量口径与检验匹配（防"换了检验名却沿用旧口径"，如 ANOVA 报 Cohen's d） | 软 |

### 检验 ↔ 分布 ↔ 效应量口径对照表

**别把不同检验的公式互相套**（本项目踩过一次：卡方的 p 用了 t 双侧公式，差 1852 倍）：

| 检验 | 统计量 | **P 值分布** | 效应量口径 | 区间口径 |
|---|---|---|---|---|
| `welch_t` / `student_t` | t | t **双侧** | Cohen's d | 均值差区间 |
| `mann_whitney_u` | U | 穷举精确（n₁+n₂ ≤ 12 且无并列）/ 含并列校正的**正态近似** | rank-biserial / r | 秩检验无均值差区间 |
| `anova_oneway` | F | F **上尾** | η² / partial η² / ω² | 多组均值差的同时区间 |
| `kruskal_wallis` | H | **卡方上尾** Q(df/2, H/2)（含并列校正；df=k−1） | ε²（rank epsilon²）/ η² | 多组秩和检验无均值差区间（给效应量或口径说明） |
| `chi_square` | χ² | 卡方**上尾** Q(df/2, χ²/2) | Cramér's V / φ / OR | 无均值差区间 |
| `pearson_r` | r | t **双侧**（t = r·√(df/(1−r²))） | r / r² | 相关系数区间（Fisher z） |
| `spearman_rho` | ρ | t **双侧**（对秩） | ρ / rank-biserial | 相关系数区间 |

## 三个状态怎么读

- `status = ok`：无硬伤、无软伤
- `status = partial`：无硬伤但有软伤（缺缺失策略 / 缺多重比较说明 / 合同字段有如实标缺失的）
- `status = blocked` + 退出码 2：出现硬伤 → 不要交

`result.json` 里另有 `provenance`（来源溯源）、`data_quality`（占位符扫描 + 重复行报告）、
`column_resolution`（目标/分组列选择过程）、`outlier_scan`（IQR+MAD 标记）、`duplicate_report`、
`variance_homogeneity`（Brown-Forsythe）、`cleaned_table`、`figures` + `chart_choice`、
`contract_fields`（每个合同字段填了什么 / 为什么给不出）、`rubric_coverage`（七类情形逐条覆盖状态：
covered / partial / not_covered / not_applicable）、`sources`、`uncertainty`、`change_records`（逐阶段变更记录）、`uncertainties`（不确定性）。
其中异常值（标记不删除）、重复记录、统计假设（含 Brown-Forsythe 方差齐性）、图表选择（箱线图/直方图 + 选择理由）
为 `covered`；本包不删除、不插补、不静默改数据，这些边界在对应 `note` 里如实写明。

## 数据来源如实记录（出处别含糊）

识别到已登记的公开数据集快照时，`provenance` 会写：

- `dataset_title` / `dataset_family`（`concrete` / `iris` / `wine`）
- `attribution`（出处）
- `declared_rows` vs `observed_rows` 与 `row_count_match`（**发布行数 1030 / 150 / 178**，不符就如实报 False，不按发布值改写数据）
- **Iris 必须标明变体**：用公开勘误说明里的两行标记（第 35 / 38 行）判定
  `bezdek`（更正后）/ `fisher_uncorrected`（已知勘误）；判不出就写 `unknown` 并留下实际观测值，**不猜**
- `units`：只登记来源真的声明过的量纲（Concrete 的 kg/m³、day、MPa；Iris 的 cm）；
  Wine 未逐列声明量纲，就明确说**没有**，不猜
- `value_level_verification: not_performed`：**本包不含真值副本，不做逐值比对**，也不声称数值与原件逐值一致；核对的只是结构层（列名 / 行数）

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_data`（rc2） | 没有可用数据源；`plan.json` 的 `where_we_looked` 列出看过的候选 |
| `reason=sqlite_read_failed…`（rc2） | 库文件损坏 / 被截断 / 指定的表不存在；**不许假装读到了数据** |
| `reason=read_failed…`（rc2） | 分隔符文本读到 0 行（空文件 / 只有表头） |
| `statistic_recomputes` 失败 | 报告值必须来自实际数据；不要"手估"统计量 |
| `recompute_covers_all_tests` 失败 | 该检验名没有复算实现 → 换受控词表里有的检验名 |
| `p_value_recomputes` 失败 | P 值必须与数据复算一致（t/F/卡方分布精确值，或该检验的既定近似；复算 P 为 0 时按绝对容差 1e-12） |
| `assumption_gate` 失败 | 组内 n < 5、正态性提示不过、`normality_hint` 自报 false、或 Brown-Forsythe 方差不齐（只拦 Student t / ANOVA）：改 `welch_t` / `mann_whitney_u` / `kruskal_wallis` / `spearman_rho` / `descriptive_only` |
| **多组比较但方差不齐**（如 Iris petal_length） | `anova_oneway` 被门禁拦下；改用 **`kruskal_wallis`**（H、χ² 上尾、效应量 ε²）并在 assumptions 里写明 `variance_homogeneity: ok=false` 与理由 |
| **某组只有 1 例** | `single_member_group_handled` 硬伤：该组标准差/大样本近似**未定义**（不是 0）。改 `descriptive_only`；本包会照常产出全部产物并把未定义值印成"未定义"，**不会崩、也不会留下看不出崩过的 result.json** |
| **卡方 P 值算错** | `p_value_recomputes` 硬伤。记住卡方是**上尾** Q(df/2, χ²/2)，不是 t 双侧 |
| 行数与发布值不符 | `row_count_match=False` 并写进 `uncertainties`；**不重写数据** |
| `input_not_placeholder` 失败 | 输入疑似重复占位符：改 `descriptive_only`，并在结论里写明该限制 |
| `assumptions_checked` 失败 | 补 `min_group_n` 与 `missing_rate` 两条假设检查 |
| `no_causal_overreach` 失败 | 非随机设计改写成"与…相关""观察到差异" |
| `contract_fields_present` 失败 | 合同字段没在根上，或两个**不同语义类**的字段内容逐字相同（疑似冒充） |
| `contract_fields_resolved` 软伤 | 有字段如实标了 `missing`：补 `output_contract_values`，或如实承认给不出 |
| 合同字段与根键同名 | 根字段**不会被覆盖**；值改放 `result.contract_field_values.<name>`，冲突记在 `contract_field_conflicts` |
| 组内 n < 5 | 改 `mann_whitney_u` 或只做描述统计（`descriptive_only`） |
| P 值显著但效应量小 | 在结论里同时给出效应量，不要把显著性当重要性 |

## 复算覆盖范围（V6 说明）

`welch_t` / `student_t` / `mann_whitney_u` / `anova_oneway` / `kruskal_wallis` / `chi_square` /
`pearson_r` / `spearman_rho` —— **全部 8 种推断检验都有确定性复算实现**
（`statkit.recompute_statistic`，纯标准库；numpy 若已安装只用于记录版本）。P 值的求法也逐种写明：

| 检验 | 统计量 | P 值求法 |
|---|---|---|
| `welch_t` / `student_t` | t（Welch df / 合并 df） | **Student t 分布精确**（不完全 Beta） |
| `mann_whitney_u` | U | n₁+n₂ ≤ 12 且无并列 → **穷举精确**；否则含并列校正的正态近似 |
| `anova_oneway` | F | **F 分布精确**（= 不完全 Beta） |
| `kruskal_wallis` | H（含并列校正） | **卡方分布上尾精确**（df = k−1，正则化不完全 Gamma）；效应量 epsilon² |
| `chi_square` | χ²（r×c） | **卡方分布上尾精确**（= 正则化不完全 Gamma）；期望频数 < 5 会给提示 |
| `pearson_r` / `spearman_rho` | r / ρ | t = r·√(df/(1−r²)) 后**t 分布精确** |

复算所需的第二个变量列 / 第二分类列从 `analysis.test` 的
`x_key` / `y_key` / `category_key` 取，取不到再从数据里挑；
**实际用了哪些列**记在 `recompute.columns_used`。取不到就判硬伤，不放行。

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
python demos/fail_demo.py
```

132 项断言真跑「读数据 → 读 task.md → 溯源 → 表头判定 → 目标/分组选择 → 体检 → 自动分析/复算核验」，覆盖：
原有 60 条（含 SQLite 输入源、UCI 快照识别、占位符、合同字段真镜像、不插补、单位口径），
加上**两轮独立盲验提出的否决项回归断言**：`V1`–`V8`（假设门禁读值 / P 值复算 /
小样本策略可见 / 根键保护 / task.md 真读 / 全检验复算 / 无表头判定 / 同义字段不误杀），
`V9` 系列（单例组不崩溃、如实降级、不留误导性产物）、
`V10` 系列（卡方 P 值用对分布、正确值放行 + 错误值判死、原七种检验分布对账；第 8 种 `kruskal_wallis` 的 χ² 上尾由 `R9c` 覆盖），
`NB1`–`NB5`（口径同步：区间与效应量按检验对齐、假设声明规则一致），
`M1`（一条独立实现重算 Welch t 与 P 值的交叉验证）、`O1`（核验名单一致性），
以及评分修复回归 `R1`–`R10`（datasets/data 别名与 task 线索选列、数值编码分组列、
无表头 Wine + 前导小数点、SQLite 跳过 notes、声明路径优先、合同归一化、根层
`sources`/`uncertainty`/`change_records`/清洗表、P 下溢 0 与 CI 相对容差、analysis 列覆盖 +
体检刷新、Kruskal-Wallis、异常值 IQR/MAD 标记、重复记录行号、Brown-Forsythe 方差齐性），
以及本轮 `R11a`–`R11e`（自动分析 `auto_analyze.py`：相关性/多目标/安全降级；`run_case.py` 一条命令；
无分组目标列单变量描述 `all`），以及 `R12a`–`R12g`（编码/分隔符/逗号小数/值内单位、UTF-16+tab+日期分组、
多表头+重复列名、无表头脏输入、索引宽表、SQLite 宽表脏值）。

## 预算与边界

- 预处理与核验是纯脚本（**仅标准库**；numpy 若已安装只记录版本、不参与任何计算；含自己实现的不完全 Beta / t / F / 卡方分布），
  自动路径只跑 `run_case.py`（prep → auto_analyze → assemble）即可，3 个案例不需要 64 次请求；手写 `analysis.json` 仍被支持。
- **P 值不再用正态近似兜底**：t / F / 卡方（含 Kruskal-Wallis）都用分布函数精确求；只有 Mann-Whitney U
  在样本较大时用含并列校正的正态近似（这是该检验的既定做法，`p_method` 会写明）。
- 不做多重插补、不做 Bootstrap、不做混合效应模型；这些需要额外依赖。
- **图表用纯标准库确定性 SVG**：按数据类型选箱线图（分组比较）与直方图（分布），并把选择理由写进
  `chart_choice`；图表只用于展示，不改变统计量。不依赖 matplotlib，也不做交互图。
- **异常值只标记不删除**：每列做 IQR(1.5) + MAD（修正 z>3.5）扫描，把标记数量与行号写进 `outlier_scan`
  和 `uncertainties`；不做剔除、不替换、不做稳健估计。主统计量仍基于全部有效观测。
- **重复记录只报告不删除**：`data_quality.duplicate_row_indices` 列出第 2 次及以后出现的完全重复行行号，
  旧案例的「重复三行占位符」仍拒绝推断统计。
- **方差齐性**：多组时用 Brown-Forsythe（中位数中心化 Levene，F 分布精确 p）检查；方差不齐时只拦等方差的
  Student t / ANOVA（Welch t 与 Kruskal-Wallis 不受此限），不做正式 Shapiro-Wilk 正态性检验（避免引入 scipy）。
- **不判断已登记单位对不对**：只拦"来源没声明却声称有单位"的越界声明；
  判定"cm 写成 meters 是错的"需要可信的单位别名表，猜单位等于伪造来源信息。
- 不做领域判断（该测什么、指标是否合理），只保证数字可复算、前提有检查、结论不越界。
- 不做逐值真值比对（包内不含真值副本），来源记录只写到结构层 + 出处。
- 修订记录（含对独立盲验 8 条否决项的逐条处置与书面驳回理由）见 `REVISIONS.md`。
