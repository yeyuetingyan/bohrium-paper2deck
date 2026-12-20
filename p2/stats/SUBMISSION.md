# SUBMISSION.md

## 好任务

**面向的任务**：**科研数据分析与结果解读**（challenge-c0e1e220）—— 从原始数据算出描述统计、
先做前提体检、选检验并报告统计量 / P 值 / 效应量 / 置信区间，**并用原始数据把报告的数字复算一遍**。

**适用对象与场景**：要出"结果"段的研究者；被审稿人质疑统计口径的修订；需要把"这个 P 值怎么来的"
交代清楚的场合；**输入是数据库导出的表而不是干净 CSV** 的时候。

**真实问题**：科研人员拿到的往往不是一份干净的表，而是数据库查询结果、导出的 CSV、或
拼凑出来的快照。统计写作的常见问题是四个，都能被机器核验，所以值得做成流水线：

1. **数字不可复算** —— 报了一个"看着合理"的统计量，但没人能重算；
2. **来源说不清** —— 用的是哪个库、哪张表、哪几列、哪个版本的数据集，全程没人交代；
3. **前提没检查 / 越界** —— 组里只有 3 个样本就上 t 检验；数据有缺失却悄悄插补；
   观察性设计写成"干预导致血糖下降，证明疗法有效"；
4. **拿占位符当真数据** —— 输入其实是几行重复的占位记录，照样算出一串漂亮的 P 值。

**典型输入**：`/input/case.json`（含 `output_contract`、可选 `design` / `group_key` / `value_key` /
`table_name`）+ 数据源（`.db` / `.sqlite` 库文件，或 `materials/` 下的 CSV/TSV 快照，或
`case.json` 内嵌 `rows`/`table`）。

**期望产出**：`result.json`（合同字段真的填在根上；根层含 `sources` / `uncertainty` / `change_records` /
`cleaned_table` / `figures` / `chart_choice` / `outlier_scan` / `duplicate_report` /
`variance_homogeneity` / `column_resolution`）、`analysis.md`、`results-table.csv`、`cleaned-table.csv`、
`figures/*.svg`、`recompute.json`、`verification.json`、`report.md`。

**明确不处理**：不做多重插补 / Bootstrap / 混合效应模型；不做异常值剔除或稳健估计（IQR/MAD **只标记不删除**）；
不做静默去重（重复行只报告行号）；不做正式 Shapiro-Wilk（避免引入 scipy）；
不做领域判断（该测什么指标）；不做逐值真值比对；不做交互图。

## 好作品

| 部分 | 职责 |
|---|---|
| `scripts/statsmath.py` | **分布与检验的纯标准库实现**：正则化不完全 Beta / Gamma、Student t 双侧 p 与分位点、Welch/Student t、Mann-Whitney U（小样本穷举精确）、单因素 ANOVA、**Kruskal-Wallis（含并列校正 + χ² 上尾 + ε²）**、r×c 卡方、Pearson/Spearman、**Brown-Forsythe 方差齐性**、**IQR+MAD 异常值标记**、合并 d、均值差置信区间 |
| `scripts/statkit.py` | 原语：描述统计、Welch t（含精确 p 与方法说明）、偏度式正态性提示、因果语言检测、冒称检测（否定语境感知）、表格解析、**文本编码探测（BOM/UTF-16/UTF-8/GB18030/Big5/cp1252）**、**数值+单位解析（千分位/逗号小数/欧洲写法/值内单位）**、**统一复算入口 `recompute_statistic`（8 种推断检验 + descriptive_only）** |
| `scripts/datasource.py` | **输入源适配层**：内嵌 → **`case.json` 声明路径（`datasets`/`data` 等）优先** → SQLite（列表 / **跳过 readme/notes/provenance 说明表**选数据表 / 读列）→ 分隔符文本（**跳过 readme/task/notes 文件**）；记录编码与值内单位；UCI 快照识别（Concrete / Iris / Wine，含 Iris 变体判定）；占位符扫描；重复行行号报告；**task.md 读取**；运行环境与脚本指纹 |
| `scripts/tabular.py` | **表头与分隔符判定**：按整列类型一致性区分"有表头 / 无表头"，无表头时保留首行、生成列名、按列位置解析 case.json 的列指示；**分隔符按列数一致性选择**（含 `, ; tab |`）；**多表头/重复列名去重**（`value` / `value_2`）；**列名归一化与中英文别名匹配**（含日期/时间分组键）；**数值解析接受 `.28` / `-.5` / `1.` 及带单位/逗号小数** |
| `scripts/figures.py` | **纯标准库确定性 SVG 图表**：按组箱线图 + 直方图；输出 `figures/*.svg` 与 `chart_choice`（图表选择 + 理由）；不依赖 matplotlib |
| `scripts/contract.py` | **合同字段真镜像**：**合同归一化单一入口 `normalize_contract`（dict / list / JSON-Schema `properties`+`required` / `fields` / JSON 字符串）**；按字段语义逐个解析 → 真实内容 / 如实标 missing；**规范根键保护**；区分同义字段与真造假的防伪检测；七类情形覆盖自证（异常值/统计假设/图表选择/重复记录等） |
| `scripts/stats_prep.py` | 预处理：数据结构与缺失统计、来源溯源、表头判定、**目标/分组列自动选择（case 别名 + task.md 线索 + 数值编码分组列门控）**、分组/单变量总体描述统计、**异常值扫描（IQR+MAD 只标记）**、前提体检（含 **Brown-Forsythe 方差齐性**）、候选检验、禁止项、task.md 记录 |
| `scripts/auto_analyze.py` | **确定性自动分析**：读取 `plan.json` + `data.json`，按 n/缺失/偏度提示/Brown-Forsythe 选择 8 种受控检验或 `descriptive_only`；自动生成 `analysis.json`（含效应量、CI、假设、结论），支持相关扫描 `correlation_scan` 与多目标 `secondary_tests`；选择依据写入 `test_selection` |
| `scripts/run_case.py` | **一条命令流程**：`stats_prep` → `auto_analyze` → `stats_assemble`，子进程强制 `PYTHONDONTWRITEBYTECODE=1`，减少固定案例漏步骤/手估数字 |
| `scripts/stats_assemble.py` | **复算核验（统计量 + P 值 + 效应量 + CI；p=0 绝对容差 + CI 相对容差）** + 逐条检查 + **分析列覆盖并刷新体检** + 假设门禁（方差齐性只拦等方差检验）+ 生成结果表/分析报告/复算明细/**清洗表/图表** + 状态判定 + 合同字段填充 + 根层 `sources`/`uncertainty`/`change_records`；透传 `test_selection` / `secondary_tests` / `correlation_scan` 并复算多目标 |
| `references/method-selection.md` + `references/effect-size-ci.md` + `references/input-and-contract.md` | 方法选择规则、8 种检验的效应量/区间口径、输入源与合同归一化说明（可复用参考文档） |
| `templates/analysis_spec.template.json` + `templates/report-outline.md` | 手写 `analysis.json` 最小结构模板与报告复核提纲 |
| `examples/make_fixtures.py` | **运行时**生成自检夹具（含临时 SQLite 库：UCI 表放库里 / 干扰表 / 无数值列表 / 损坏库 / 占位符 / 无表头文件 / 同义与撞车合同） |
| `tests/selftest.py` | 132 项断言真跑全流程（含 R1–R10 评分修复回归 + R11 自动分析/多目标/降级/一条命令 + R12 编码/分隔符/脏值/多表头/索引宽表/SQLite） |
| `demos/fail_demo.py` | 30 秒现场抓错演示 |
| `REVISIONS.md` | 独立盲验 8 条否决项的逐条处置（改了什么 / 为什么 / 哪处有意收紧 / 哪处书面驳回） |

**主要判断规则**：

1. **复算**：统计量用 `work/data.json` 重算，与报告值差超容差 → 硬伤；
   **P 值同样复算**（绝对差 ≤ 1e-12 **或** 相对偏差 ≤ 0.10；复算下溢为 0 时按绝对差判，
   报 0 通过、报 0.05 仍硬伤）；报推断检验却复算不出来 → 也是硬伤
   （`recompute_source_independent`，**换输入源绕不过去**）；
   **8 种受控推断检验各有复算实现**（`recompute_covers_all_tests`，**改名字也绕不过去**）；
   效应量与 CI 也复算（CI 端点按相对 ≤1% 或绝对 ≤0.01，大尺度不误杀）。
2. **假设门禁**：门禁**读结论**——`analysis.assumptions` 里自报 `ok:false` 的项、
   prep 从数据算出的 `min_group_n.ok=false`、任一 `normality_hint` 不满足、
   **Brown-Forsythe `variance_homogeneity.ok=false`（只针对假设等方差的 student_t / anova_oneway）**，
   命中就不许使用相应参数检验（`assumption_gate` 硬伤）；
   改非参数检验（`mann_whitney_u` / `kruskal_wallis` / `spearman_rho`）、`welch_t`（不假设等方差）或
   `descriptive_only` 才放行（这正是"不过就换非参数或只做描述"的落地）。
3. **来源溯源**：SQLite 必须写明库文件（含 sha256）、选中的表、列清单与选表理由；
   识别到公开数据集要核对发布行数（Concrete 1030 / Iris 150 / Wine 178），不符就报 False 而不改写数据。
4. **Iris 变体**：用公开勘误说明里的第 35 / 38 行标记判定 `bezdek`（更正后）还是
   `fisher_uncorrected`（已知勘误）；判不出写 `unknown` + 实际观测值，**不猜、不笼统写成"iris 数据集"**。
5. **表头判定**：真实 UCI 原件没有表头。按整列类型一致性判定；判为无表头就保留首行、
   列名不取数据值、并把判定依据写进 `notation` / `data_format` / `uncertainties`。
6. **占位符**：行数 ≤ 3、或行数 ≤ 12 且每行完全相同 → 判为疑似重复占位符，
   报推断检验直接判死；降级 `descriptive_only` 才放行，且必须写进结论与不确定性。
7. **体检门禁**：`min_group_n` 与 `missing_rate` 必须都检查过；缺失策略必须声明（非法值 → 硬伤）；
   **声明插补 → 硬伤**（`imputation_not_performed`，本包不做插补、不推断总体）。
8. **缺件判死**：没效应量、没置信区间 = 硬伤；非参数检验不适用 Cohen's d 与均值差 CI，
   改报与检验对应的效应量或口径说明（口径不符不算"缺件"）。
9. **因果越界**：非随机设计出现"导致/证明有效" → 硬伤；写"未证明因果关系"不误报。
10. **合同字段**：每个字段按语义填真实内容；给不出的**如实标 `missing` 并写明原因**，
    **绝不把同一坨数据复制到所有字段名上**；与规范根键同名时**不覆盖根字段**（值改放子对象并记录冲突）。
11. **task.md**：读到就记 sha256 / 全文 / 命中的约束句式；没读到就如实记"找过哪里"，**不假装读过**。
12. **单位口径**：来源没登记量纲就不许声称有单位（`units_scope_honest`）。
13. **目标/分组选择**：case.json 显式键（`target/target_column/value_key`、`group_by/group_key/group`，
    归一化大小写/空格/下划线/中英文别名）最高优先 → `task`/`task.md` 提及（多个数值列按原文出现顺序）→
    低基数数值编码分组列（如 Wine `class=1/2/3`，**仅当任务明确写"按…分组/比较…类别/组间"**）→
    默认单变量描述；**分组列永远不会被默认成目标列**。`column_resolution` 记来源与候选。
14. **合同归一化**：`output_contract` 的 dict / list / JSON-Schema `properties`+`required` / `fields` /
    JSON 字符串统一经 `normalize_contract` 归一化成字段映射；`build_result` / `check_fields` 同一入口，
    不再因 list/JSON-Schema 形态崩溃；根层固定补 `sources` / `uncertainty` / `change_records`。
15. **数据源解析**：优先 `case.json` 声明的 `datasets` / `data` / `data_file` 等路径；
    扫描时跳过 readme/task/notes 等说明文件与 SQLite 的 readme/notes/metadata/provenance 说明表
    （显式指定的表除外）；仅说明文件时如实 `no_data`。
16. **方差齐性**：多组时做 Brown-Forsythe（中位数中心化 Levene，F 分布精确 p），结果写进
    `plan.assumptions` / `result.variance_homogeneity` / `rubric_coverage`；方差不齐时只拦等方差检验。
17. **数据质量**：异常值每列 IQR(1.5)+MAD（修正 z>3.5）**只标记不删除**（`outlier_scan` 给数量与行号）；
    重复行只报告（`data_quality.duplicate_row_indices`）；清洗表 `cleaned-table.csv` 只按分析列做完整案例筛选，
    不改写值、不插补、不去重、不剔除异常值，变更记入 `change_records`。
18. **图表**：纯标准库生成箱线图（分组比较）与直方图（分布）SVG，记录 `chart_choice`（推荐图型 + 理由 + 已生成清单）；
    `figures` 合同字段现在填真实清单，不再恒为 missing。
19. **自动分析**：`auto_analyze.py` 按 plan 的体检结果自动选择检验，直接复用 `statkit.recompute_statistic` 生成数字；
    选择依据落盘 `test_selection`，不新增硬门槛；`run_case.py` 可用一条命令跑完三步。
20. **单变量与多目标**：无分组时目标列仍计算单变量总体描述（`descriptives.all`）并进 `results-table.csv`；
    任务点名多个目标列时主分析之外逐个写入 `secondary_tests` 并在组装阶段独立复算（未做跨目标校正，如实写明）。
21. **单位字段**：来源未声明量纲时 `units_evidence` 返回 `{"units": null, "unit_status": "not_declared", "reason": ..., "source": ...}`，
    合同 `units` 字段给出真实说明而不是编造单位，也不再用空 missing 白白降低完整性。
22. **边界输入（R4）**：分隔符文本按 BOM/UTF-16/严格 UTF-8/GB18030(GBK)/Big5/cp1252 解码并记录
    `encoding`；`,` `;` tab `|` 按列数一致性判定；千分位逗号、逗号小数、欧洲写法、值内单位
    （`12 mg` / `12,5 mg`）进入数值解析；值内单位唯一时 `declared_in_values`、多单位 `mixed_in_values`；
    多表头（标题/单位行 + 列名行）与重复列名（`value`/`value_2`）稳定处理且不静默覆盖；
    `date`/`datetime`/日期 可作分组键；自动选目标避开 `id`/`index`/`rowid` 索引列；
    SQLite、无表头、索引宽表等既有分支共用解析逻辑并落到统计量；不新增硬门槛。

## 好效果

**做过的验证**（全部可复跑；命令与输出都是实际跑出来的，不是描述）：

- `python tests/selftest.py --json tests/selftest-report.json` → **132 项断言全过，rc=0**。
- 合成数据（41 行、两组各 20 例、1 个缺失）：描述统计可复算（干预组均值 1.099、对照组 0.5405）；
  Welch t **报告 5.8069 = 复算 5.8069445（Δ=4.5e-05）**；
  **P 值报告 1.5978e-06 = 独立复算 1.5978046e-06（相对偏差 2.9e-06）**；
  效应量 d=1.8363（复算 1.8363171）、95% CI [0.363, 0.754]（复算 [0.3629586, 0.7540414]）。
- **P 值精确性经独立对拍**：本包 `statsmath` 用标准库实现正则化不完全 Beta 函数，
  算出的 t 双侧 p 与验收方用独立方法（连分式 + 400 万点辛普森积分）得到的
  `1.597804604269867e-06` **逐位相同**；`t_ppf(0.975, 30)` = 2.0422724（查表 2.042272）、
  `t_p(2.0, 2)` = 0.1835034（查表 0.183503）。
- **跨输入源一致性**：同一份 41 行数据分别以 CSV 与 SQLite 库给出，
  两者复算出的 Welch t **完全相同**（断言 `E4`）。SQLite 用例里库里还放了一张干扰表
  `subject_codes`，选表仍正确选中 `measurements` 并写出理由（断言 `E1`/`E2`）。
- **库里放 UCI 表也识别**：Iris 表在 SQLite 中时，数据集族 / 版本 / 行数核对同样成立（断言 `F8`/`F9`）。
- **独立实现交叉验证**：自检内用**不 import 本包原语**的 raw 公式（连分式求 p、二分求分位点）
  重算 Welch t 与 P 值，与包内复算值差 < 1e-3 / < 1e-12（断言 `M1`）。
- **行数核对**：Concrete 用 1029 行喂进去 → `row_count_match=False` 并如实上报，数据未被改写（断言 `F6`）。
- **Iris 变体可区分**：更正版本判 `bezdek`，未更正版本判 `fisher_uncorrected`，两者都不含糊（断言 `F3`/`F4`）。
- **占位符**：3 行全同 → 判疑似 + 拒绝码；此时报 `welch_t` → `input_not_placeholder` 硬伤 + rc2；
  降级 `descriptive_only` → 放行且限制写进不确定性（断言 `G1`~`G4`）。
- **损坏的库**：带 SQLite 文件头的截断文件 → `sqlite_read_failed` + rc2，
  写明是哪个文件读不出来，**不假装读到了数据**（断言 `F10`）。
- **合同字段防回归**：不同语义类的字段被填成同一坨数据会被判失败（断言 `V8c`）；
  给不出内容的字段（非 SQLite 输入的 `database_fields`）如实标 `missing` 并只算软伤（断言 `H5`）；
  `figures` / `cleaned_table` / `figures` 可得的合同字段现在真实填上（断言 `R1`/`R3`）。
- **第一轮评分修复真跑真实 UCI 形态探针**（输入与本包分离，只作本地验证，未打进提交包）：
  Concrete(1030) 选 `compressive_strength`、无硬造分组，descriptive_only → rc0/ok、清洗表 1030 行、直方图 1 张；
  Iris(150, headerless `bezdekIris.data`) 保留首行、判 `bezdek` 变体、选 `species`/`petal_length`；
  因 Brown-Forsythe p≈0 方差不齐，ANOVA 被 `assumption_gate` 拦下（rc2/blocked），
  改 `kruskal_wallis` → rc0/ok，H=130.411049、p=4.80e-29、ε²=0.873545（与独立参考实现一致），
  箱线图 + 直方图 2 张；Wine(178, SQLite 表 `wine`，另有 `notes` 表) 跳过说明表选 `wine`，
  选 `class`/`alcohol`；`alcohol` ANOVA → rc0/ok（BF p=0.550，η²=0.6069），
  改看 `flavanoids` 时列覆盖刷新体检（BF p=1.4e-05 → ANOVA 被拦，`kruskal_wallis` → rc0/ok，ε²=0.7340），
  10 个 list 合同字段全落根上。
- **本轮 R3 自动分析/多目标实跑证据**（断言 `R11a`–`R11e`；本机夹具，输入与包分离）：
  - Concrete 形态：无分组、任务写“描述统计与相关性分析” → `plan.descriptives.all` 给 n=1030 单变量统计；
    `auto_analyze.py` 选 `pearson_r`，生成 8 个预测列的 `correlation_scan`，`stats_assemble.py` rc0/ok，
    统计量/P 值独立复算 Δ=0；
  - Iris 形态：三组 `species` / `petal_length` → 自动在 ANOVA/Kruskal-Wallis 间按 Brown-Forsythe 结果选择
    （合成夹具 ANOVA，真实方差齐性失败夹具走 Kruskal-Wallis），效应量口径匹配、rc0/ok；
  - Wine 形态：`class` / `alcohol` + `flavanoids` → 主分析 `alcohol`，`secondary_tests` 自动分析 `flavanoids` 并独立复算；
    无单位来源写 `unit_status=not_declared`，`status=ok`；
  - 占位符/单例组 → `descriptive_only`；两组 n=2 → `mann_whitney_u`；均 rc0、无硬伤；
  - `run_case.py` 一条命令端到端 rc0、六类产物齐全。
- **本轮 R4 边界/输入健壮实跑证据**（断言 `R12a`–`R12g`；本机夹具，输入与包分离）：
  - GBK + 分号 + 逗号小数/千分位 + 值内单位：解码为 `gb18030`，`delimiter=";"`，与同值干净 UTF-8 参考的
    `descriptives` 逐项完全相同；`units.unit_status=declared_in_values`、`units.value="mg"`，清洗表保留
    `"12,5 mg"` 原始字符串；
  - UTF-16 LE BOM + tab + 日期列做分组键：`rows=15`、`encoding=utf-16-le`、`delimiter="\t"`、3 个日期组各 5 行，
    自动分析选 ANOVA/Kruskal-Wallis 并 rc0/ok；
  - 多表头（标题行 + 列名行）+ 重复列名：列为 `["group","value","value_2"]`，标题行不混入数据，
    `value` 与 `value_2` 都保留（首行 `1/10`，末行 `12/120`），主分析仍用 `value` 且 `status=ok`；
  - 无表头 + 分号 + 逗号小数：首行保留、`column_1..column_3`、20 行全部进入统计，
    自动分析 rc0/ok（旧无表头分支不回退）；
  - 索引宽表：7 列全保留，自动选 `date` 分组、`score` 目标并避开 `id` 索引列，各组均值与分析结果
    由原始数据复算；
  - SQLite 宽表 + 文本脏值（`1.234,5 mg` / `12,5 mg`）：保留 SQLite 路径，25 行全部落到统计量，
    `unit_status=declared_in_values`、rc0/ok；
  - 正常样例（Concrete / Iris / Wine 同输入）：与基线 `ref-167606` 的主检验/统计量/P 值/效应量逐位相同，
    仍为 `status=ok` 或 `partial→ok`（仅新增字段/编码记录，不改主数值）。
- 十组"故意做错"的分析都被抓到（断言 `C1`~`C10`），两条降级路径照旧（断言 `D1`/`D2`）。
- **确定性**：连续两次运行自检，报告文件 sha256 完全一致。
- **包卫生**：30 个文件、约 634 KB（以 `Get-ChildItem -Recurse -File | Measure-Object Length -Sum` 实测为准）、
  单文件最大约 132 KB（`tests/selftest.py`），全部为 UTF-8 纯文本，无二进制、无 `.db`、无 `__pycache__`
  （远低于 50 文件 / 500KB 单文件 / 2MB 总上限）。
- `python demos/fail_demo.py --brief` → `全部通过`，40 条反例/降级条目 **0 条漏掉**。
- **本次提交未改动** `bohrium/monthly/`（基线目录）下任何文件。

### 独立盲验 8 条否决项的修复与回归（`V1`–`V8`）

验收报告：`status/verify-stats-2026-12-13.md`；逐条处置见本包 `REVISIONS.md`。
每条都新增了**会真的失败**的回归断言，不是"存在即通过"：

| 否决项 | 改了什么 | 回归断言（断的是行为，不是存在） |
|---|---|---|
| V1 假设门禁只查键名 | 门禁改读 `ok` 的值（analysis 自报 + prep 从数据算的 `min_group_n`/`normality_hint`），不过就判硬伤；非参数检验与 `descriptive_only` 仍放行 | `V1` 两组各 2 例报 Welch t → rc2 + `assumption_gate` 硬伤；`V1b` analysis 自报 `ok:false` 也拦；`V1c` 同数据改 `mann_whitney_u` 即放行 |
| V2 P 值不复算 + 示例 P 值错 | 新增 `p_value_recomputes` 硬核验；**示例 `2.2e-06` 改成 `1.5978e-06`**；效应量与 CI 也复算 | `V2` 示例值通过复算；`V2b` 填回旧值 `2.2e-06` → rc2；`V2c` 示例文件真的改对了 |
| V3 `p_note` 没落地 | 新增 `statsmath.py`（标准库 t 分布）；`p_method`/`p_inference_ok`/`p_note` 透传到 result / analysis.md / report.md / uncertainties | `V3` 小样本场景三项都在产物里且 markdown 有"样本量"；`V3b` 同时进 uncertainties |
| V4 合同字段覆盖根键 | 保护集 = 核心根键 ∪ 动态根键；值改放 `contract_field_values`，冲突落 `contract_field_conflicts` | `V4` 合同含 `case_id/status/result/checks` 时根字段类型不变；`V4b` 子对象 + moved_to；`V4c` 不谎报 |
| V5 `task.md` 从不读 | 新增 `read_task_md()`（6 个同义名），记 sha256/全文/命中约束；没有就记"找过哪里" | `V5` plan 带 sha256 与约束；`V5b` 交付物 `task` 字段带正文；`V5c` 缺失时如实记录 |
| V6 只有 welch_t 复算 | 7 种推断检验全实现复算（当时；现为 8 种，新增 `kruskal_wallis`），列来源记 `columns_used`；新增 `recompute_covers_all_tests` | `V6` `student_t`+999 → 复算 delta=993.19 → rc2；`V6b` 覆盖词表；`V6c` 卡方也真复算 |
| V7 无表头静默误读 | 新增 `tabular.py` 按列类型一致性判表头；无表头保留首行、列名不取数据值、位置化解析列指示 | `V7` 150 行且列名无数字；`V7b` 仍识别数据集与变体；`V7c` 进 uncertainties + `data_format`；`V7d` `group_index/value_index`；`V7e` 有表头不受影响 |
| V8 同义字段被误杀 | 防伪检测区分"同义别名"与"真造假"：同语义类允许同内容 | `V8` 同义合同 rc0 且 detail 含"同义"；`V8b` 各字段如实填上；`V8c` 不同语义类填成同一坨仍硬失败；`V8d` 与根键撞车走 V4 保护 |

### 第二轮复验 2 条否决项的修复与回归（`V9`–`V10` + `NB1`–`NB5`）

| 否决项 | 改了什么 | 回归断言 |
|---|---|---|
| **V10 卡方 P 值用错分布**（上一轮修复自己引入：卡方走了 t 双侧公式，χ²=15.4286/df=1 时报 0.1587 而正确值是 8.5683e-05，差 1852 倍；且门禁反向——报对判死、报错放行） | 新增正则化不完全 Gamma（级数 + Lentz 连分式），`chi2_upper_p = Q(df/2, χ²/2)`；`p_method` 改为 `chi2_upper_tail_exact`；**并逐一对账七种检验各自的 p 分布**并写进 SKILL 对照表 | `V10` 与闭式解 `erfc(√(χ²/2))` 差 <1e-15 且与旧错公式差 >1e-3；**`V10b` 报正确 p → rc0 放行**；**`V10c` 报旧错 p → rc2 硬伤**；`V10d` 七种检验分布对账 + 4 个卡方临界值全对到 1e-12 |
| **V9 单例组崩溃**（组内 n=1 时 `sd=None` 格式化 TypeError → rc1；且崩前已写一份 `partial`/空硬伤的 result.json，`analysis.md` 没生成） | `sd` 未定义改为安全格式化（`undefined(n=1)` / markdown 明写"不可计算"）；新增硬核验 `single_member_group_handled`（判据来自数据本身）；`assumption_gate` 同步加"标准差未定义"理由；`main()` 外包 try/except 把**任何未处理异常**重写成 `failed`/`internal_error` 失败记录；脚本 stdout 改 utf-8（窄编码控制台会把 `χ²` 打成 UnicodeEncodeError → rc1） | `V9` 单例组 **rc=2 而非 rc=1**、stderr 无 traceback、六产物齐全、`analysis.md` 生成；`V9b` 硬伤 + 门禁写明；`V9c` 表格/markdown 写"未定义"；`V9d` `result.json` 是 `blocked` + 硬伤列全（不再是 `partial`/空）；`V9e` 降级 `descriptive_only` → rc0；`V9f` 未处理异常留下失败记录 |
| 非阻塞 1：`ci_present` 只放宽了 MWU/spearman，ANOVA/卡方/相关仍"有数字即过" | 抽出口径表 `CI_INAPPLICABLE_NOTE`，五种非均值差检验统一按"合法区间 / 匹配效应量或口径说明 / 都没有则判死"；加软核验 `effect_size_name_matches_test` | `NB1` ANOVA 报 η² 不再判死；`NB2` 口径不符被点名；`NB3` 卡方什么都不给仍判死 |
| 非阻塞 2：`contract.py` 注释与实现矛盾、`explicit` 是死代码 | 删死代码，注释/实现/`REVISIONS.md` 三处统一为**不豁免** | 由 `V8c` 守着（注入同一坨仍硬失败） |
| 非阻塞 3：`assumption_gate` 漏读 `normality_hint` | 门禁改读三项（`normality_hint` 未声明时不强求） | `NB5` |
| 非阻塞 4：无 test 可 ok，而 `descriptive_only` 反而要声明假设 | `assumptions_checked` 改成"只要 analysis 有内容就必须声明"，两种情况同规则 | `NB4` |
| 非阻塞 5：自报字节数与实测不符 | 本轮改动后按**实测值**重写 | 见下"包卫生"行 |

**仍会失败或有限制的地方**（如实写）：

- **包自报字节数**：本轮改动后重新实测，上面"包卫生"一行按实测值写；报告文件
  （`tests/selftest-report.json`）每次运行自检都会重写，所以那个数字会随自检内容变化 ——
  **以实测为准**（`Get-ChildItem -Recurse -File . | Measure-Object Length -Sum`）。
- **不做缺失插补**：只报告缺失并检查策略声明；`complete_case` 是按完整案例处理，可能引入偏倚。
- **图表边界**：只产纯标准库 SVG 的箱线图（分组比较）与直方图（分布），不做交互图、散点/热图等；
  没有数值列/分组数据时不产图并如实标 `not_covered` / `missing`。图表只用于展示，不改变统计量。
- **异常值只标记不删除**：IQR(1.5) + MAD（修正 z>3.5）标记数量与行号写进 `outlier_scan`；
  不做剔除、不替换、不做稳健估计（`rubric_coverage.异常值` = `covered`，但边界在 note 里写明）。
- **方差齐性**：只做 Brown-Forsythe（中位数中心化 Levene，F 分布精确 p），不做正式 Shapiro-Wilk 正态性检验
  （避免引入 scipy）；方差不齐时只拦等方差的 Student t / ANOVA，Welch t 与 Kruskal-Wallis 不受此限。
- **不判断已登记单位对不对**：只拦"来源没声明却声称有单位"的越界声明。判定"cm 写成 meters 是错的"需要可信的单位别名表，猜单位等于伪造来源信息——这是有意不做的，已在 `REVISIONS.md` 里书面说明。
- **Mann-Whitney U 的 P 值**：n₁+n₂ ≤ 12 且无并列时用穷举精确；样本更大时用含并列校正的**正态近似**（该检验的既定做法，`p_method` 会写明，不是 t 分布精确值）。
- **卡方的小期望频数**：期望频数 < 5 只在 `p_note` / `aux.min_expected` 里给提示，**不做**连续性校正或 Fisher 精确检验（需要更大的组合枚举，且会让"统计量=什么"变得含混）。这是明确的边界。
- **不做逐值真值比对**：包内不含公开数据集真值副本，UCI 识别只核对结构层（列名 / 行数）并给出出处；`value_level_verification` 明确写 `not_performed`。三个 UCI 自检夹具是**同形状合成数据**，不是真实数据的复现；无表头用例用的是**同形状合成文件**，不是组织方那份原件（不把真实文件的字节打进提交包）。
- **"清洗表"边界**：`cleaned-table.csv` 只按分析列做完整案例筛选并保持原始值，**不插补、不去重、不剔除异常值、不改写单元值**；
  因此它不是"数据清洗全流程产物"（数据修复类任务用 dataclean 包），行数变化与缺失排除写入 `change_records`。
- **未把真实 UCI 文件打进提交包**：真实 UCI 探针只在本地临时目录跑过（含 headerless `bezdekIris.data`、
  SQLite 带 `.28` 文本值的 `wine.sqlite`）；包内自检夹具仍是同形状合成数据。真实文件的字节未随包提交，
  因此包内不声称"逐值真值比对"。
