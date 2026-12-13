# 修订记录（REVISIONS.md）

本文件记录一次**独立盲验**（`status/verify-stats-2026-12-13.md`）提出的 8 条否决项各自怎么处置。
验收协议要求对每条意见只有两种回应：**修**，或**书面驳回并写清为什么不改** ——
本文件就是这两类回应的落盘处。每条都附「改在哪 / 用什么证明」。

回归断言共 43 条（`V1`–`V10` 系列 + `NB1`–`NB5`），全部真跑、全部会在缺陷复现时真的失败。
修复后自检 `python tests/selftest.py` → **103/103 全过，rc=0**。

---

## V1 假设门禁只查键名不查结论 —— **已修**

**原缺陷**：`appendix` 里 `need <= names` 只判断 `min_group_n` / `missing_rate`
两个**键名**出现过，完全不读 `ok` 的值。于是两组各 2 例、体检已经写出
"组内 n < 5，不宜使用参数检验"的情况下，仍报 `status=ok`。

**改法**
- 新增硬核验 `assumption_gate`：门禁**读值**，三个来源各自设闸 ——
  1. `analysis.assumptions` 里自报 `ok: false` 的项；
  2. `plan.assumptions` 里 `min_group_n.ok == false`（prep 从数据自己算出来的）；
  3. `plan.assumptions` 里任一 `normality_hint[*].shapiro_like_ok == false`。
- 门禁只对**参数**检验生效（`welch_t` / `student_t` / `anova_oneway` / `pearson_r`）；
  非参数检验与 `descriptive_only` 正是"不过时的降级出路"，不设闸 —— 否则降级路径会被自己堵死。
- 未通过时把原因写进 `result.json.assumption_gate.reasons` 与 `uncertainties`。

**证明**：断言 `V1`（两组各 2 例 → `assumption_gate` 硬伤 + rc2）、
`V1b`（analysis 自报 `ok:false` 也拦）、`V1c`（同一个小样本改用 `mann_whitney_u` 即放行）。

---

## V2 P 值从不复算，且包自带示例的 P 值就是错的 —— **已修**

**原缺陷**：`p_value_reported` 只判断"有数字"。示例 `analysis.example.json` 报
`2.2e-06`，独立复算为 `1.5978046e-06`（相对偏差 0.377），却拿到 `ok` + 全通过。

**改法**
- 新增硬核验 `p_value_recomputes`：把 P 值也纳入复算，相对偏差 > 0.10 即硬伤。
  容差按"P 值常以两三位有效数字给出"的现实设定；报告与复算值、方法与偏差全部落盘。
- **示例改对**：`examples/analysis.example.json` 与 `analysis.sqlite.example.json`
  的 `p_value` 从 `2.2e-06` 改为 `1.5978e-06`，并注明该值由 t 分布精确求得。
- 顺带把**效应量与置信区间**也独立复算进 `recompute.effect_size` / `recompute.ci`，
  以软核验 `secondary_numbers_recomputes` 报告偏差（不判死，因为四舍五入口径各案不同）。

**证明**：断言 `V2`（示例值通过独立复算，绝对值对上 `1.597804604269867e-06`）、
`V2b`（把旧值 `2.2e-06` 填回去 → `p_value_recomputes` 硬伤 + rc2）、
`V2c`（包自带示例文件已真的改对）。

---

## V3 `p_note` / 小样本策略没落地 —— **已修**

**原缺陷**：`statkit.py` 算了 `p_note`，但下游 0 引用，产物里搜不到任何提示。

**改法**
- 新增 `statsmath.py`：用**标准库**实现正则化不完全 Beta 函数、Student t 双侧 p
  与分位点。`welch_t` 现在同时给出 `p_two_sided`（t 分布精确）、`p_normal_approx`、
  `p_method`、`p_inference_ok`、`p_note`。
- 复算层按检验给 `p_method`：t 分布精确 / F 分布精确 / 卡方分布精确 /
  正态近似（含并列校正，U 检验）。
- 这三项一路透传到 `result.json` 根上、`result.json.result` 子对象、
  `analysis.md`（新增"P 值口径"行）、`report.md` 与 `uncertainties`。

**证明**：断言 `V3`（`p_method=t_distribution_exact`、`p_inference_ok=false`、
note 含"精确"、同时出现在 result / analysis.md / report.md）、
`V3b`（小样本与门禁同时进 `uncertainties`）。

---

## V4 合同字段覆盖规范根键 —— **已修**

**原缺陷**：`build_result` 无条件 `result[name] = value`。合同里出现
`case_id` / `status` / `result` 时，`result.json` 的根字段被换成对象，进程却照旧打印 ok。

**改法**
- `build_result(..., protected=...)`：保护集 = `CORE_ROOT_KEYS` ∪ 填合同前
  `set(result)` 的动态快照。
- 撞车时**不覆盖**根字段：合同值改放 `result["contract_field_values"][name]`，
  并在 `result["contract_field_conflicts"]` 里逐条记下
  `{field, kept, moved_to, reason}`；`contract_fields` 报告里状态为 `conflict_kept`。
- 保护了哪些键写在 `result["contract_root_keys_protected"]`，可复核。

**证明**：断言 `V4`（`case_id` 仍是字符串、`status` 仍是字符串、`result` 仍是含
`statistic` 的对象、`checks` 仍是列表）、`V4b`（值改放子对象且冲突有 `moved_to`/`reason`）、
`V4c`（根结构完好时不谎报，`contract_fields_present` 通过）、
`V4d`（**重复填充**时非根键的合同字段仍在根上原位、不会因第二次填充被误挪进子对象 ——
这一条是修 V4 时自己写出来的真实回归：第一版把保护集每次都与当前根键取并集，
于是第二次刷新 `status` 时把第一次填好的 `results_table` 当成"规范根键"挪进了子对象）。

---

## V5 `task.md` 从未被读取 —— **已修**

**原缺陷**：`grep task.md` 在 scripts 里 0 命中，只读 `case.json["task"]`。
题目原文明确 "original input is /input/case.json **and task.md**"。

**改法**
- 新增 `datasource.read_task_md()`：在 `/input` 与 `/input/materials` 下按
  `task.md` / `TASK.md` / `task.txt` / `requirement.md` / `requirements.md` /
  `instructions.md` 依次查找；找到就记 `file` / `sha256` / `bytes` / `chars` /
  全文（截断时标 `truncated`）以及命中的约束句式（12 条登记句式，中英对照）。
- 没找到就**如实写"没找到"并列出找过的位置**，绝不假装读过。
- 记录进 `plan.task_md`，并镜像到 `result.json` 的 `task` 与 `task_md` 字段、`uncertainties`。
- 硬核验 `task_md_recorded`：文件在就必须记录；文件不在也必须记录"找过哪里"
  （那种情况下**不**判死，因为缺材料不是包的错，但必须如实说明）。

**证明**：断言 `V5`（plan 里带 file/sha256/全文/约束句式）、
`V5b`（交付物 `result.json` 的 `task` 字段带正文与约束清单）、
`V5c`（缺失时如实记录 + 进 uncertainties）。

---

## V6 只有 `welch_t` 会被复算，改检验名即可绕过 —— **已修**

**原缺陷**：`if tname == "welch_t"` 才复算。同一份 41 行数据改成
`student_t` + `statistic=999` 就能拿 `ok` + 全通过。

**改法**
- 新增 `statkit.recompute_statistic()`，给**全部 7 种**受控推断检验实现确定性复算：
  `welch_t`、`student_t`、`mann_whitney_u`、`anova_oneway`、`chi_square`、
  `pearson_r`、`spearman_rho`（合计 `SUPPORTED_INFERENCE`）。
  复算所需的第二个变量列 / 第二分类列从 `analysis.test` 的
  `x_key`/`y_key`/`category_key` 取，取不到再从数据里挑，并把**用了哪些列**记进
  `recompute.columns_used`。
- 三条硬核验一起兜住这个口子：`statistic_recomputes`、
  `recompute_source_independent`、`recompute_covers_all_tests`，
  外加 `p_value_recomputes`（不支持的检验名在这里也是 fail）。
- 取不到复算所需的列/分组 → 判硬伤，**不放行**。
- 顺带修好 `Mann-Whitney` 的小样本 P 值：n1+n2 ≤ 12 且无并列时用**穷举**求精确双侧 p
  （n=2/2 时只有 6 种排列，正态近似完全失效：精确 p=0.333 vs 近似 p=0.0047）。

**证明**：断言 `V6`（`student_t` + 999 → 复算 delta=993.19，硬伤 + rc2）、
`V6b`（`SUPPORTED_INFERENCE` 覆盖除 `descriptive_only` 外的全部受控词表项）、
`V6c`（卡方也真的按数据的列复算，报错值即判死）、`V1c`（U 检验精确 p 生效）。

---

## V7 真实无表头 UCI `iris.data` 被静默误读 —— **已修**

**原缺陷**：永远把第一行当表头。真实 `iris.data`（无表头）被读成 149 行、
列名变成 `5.1`/`3.5`/…、物种名被当成分组列，**零告警**。

**改法**
- 新增 `tabular.py`：按**整列类型一致性**判定表头形态，不靠猜。
  判据写死在 `reason` 里可复核：第一行若是数值格（表头不会长这样）→ 判**无表头**，
  首行作为数据保留；否则保持"首行即表头"的既有语义（旧行为不变）。
  同时按整份文件统计分隔符，支持 `,` `;` `\t` `|`。
- 无表头时列名策略：默认 `column_1..column_N`（**不推断语义**）；仅当来源在目录里
  登记过**同列宽**的数据集时，才用登记列名，并在 `header_source` 里写明"这是为可读性命名，
  量纲按名称里的 length/width 标注"。数字不再被当成列名。
- 无表头数据下，`case.json` 的列指示按**列位置**解析：`group_key`/`value_key` 里的
  `column_N` 与数字、或新增的 `group_index`/`value_index`（0 基下标），
  以及 UCI iris 的惯用序别名（`species`/`class`、`petal_length` 等）。
- 判定结论一路落盘：`plan.notation` → `result.notation` → 合同字段 `data_format`
  （notation / has_header / delimiter / rows_used_as_data / reason / header_source），
  并写进 `uncertainties`。有表头时不误报。

**证明**：断言 `V7`（无表头 → 150 行、不丢首行、列名不含数字）、
`V7b`（仍识别为 iris、`fisher_uncorrected`、给出 header_source）、
`V7c`（uncertainties + `data_format` 字段都写明）、
`V7d`（API 风格 `group_index`/`value_index` 按列位置解析成功）、
`V7e`（有表头的常规文件不受影响）。

---

## V8 同义字段名被误判为"同一坨数据冒充" —— **已修，但有一处**有意收紧

**原缺陷**：防伪检测"任两字段内容逐字相同即判失败"。而
`results_table`/`summary_table` 这类**同义字段名**本来就该填出相同内容，
于是合法合同被 blocked。

**改法**：把"内容相同"拆成两种情况再判 ——
- 两个字段属于**同一语义类**（由 `contract.classify` 映射，如
  `results_table`/`summary_table` 都 → `results_table`）→ 判为**同义别名**，
  不算造假，允许同内容多份拷贝，并把分组记进 `contract_fields_present` 的 detail
  （`识别为同义/显式重复字段（不算造假）：{'results_table': [...]}`）。
- 语义类**不同**却逐字相同 → 仍然判造假，硬失败。

**有意收紧（书面说明，不是沉默略过）**：`analysis.output_contract_values`
**显式注入**的内容**不豁免**本检查。理由：注入是"唯一覆盖入口"，若豁免，
Agent 只要往每个字段注入同一坨 `{"blob": 1}` 就能把防伪机制整体关掉 ——
那正是这道检测要挡的事。同义字段的豁免已经解决误杀，注入不需要再开口子。
如果将来真的出现"两个不同语义类必须填相同内容"的合同，正确做法是
给其中一个写明来源（例如放进 `contract_field_values` 的独立键），而不是关掉检测。

**证明**：断言 `V8`（同义合同 → `contract_fields_present` pass、rc0、detail 含"同义"）、
`V8b`（同义字段各自都被如实填上）、`V8c`（不同语义类填成同一坨 → 仍硬失败）、
`V8d`（`missing_policy` 与规范根键撞车时按 V4 保护）。

---

## 一并修掉的提示性问题（验收报告"没验到/存疑"与三处整洁问题）

| 项 | 处置 |
|---|---|
| `reason` 粒度：指定不存在的表只报 `no_data` | `stats_prep.py` 现在按真实原因归成 `sqlite_read_failed` / `sqlite_table_empty` / `read_failed` / `no_data`，细节留在 `reason_detail`。断言 `F10` 覆盖 |
| `HARD` 常量定义后未被使用 | 补断言 `O1`：`HARD` 名单必须与实际跑出来的硬项集合**逐一相等**（现在相等，且改歪了会被抓到） |
| `contract.py` 里 `prep_cheks` 拼写错误 | 改为 `prep_checks` |
| `analysis.md` 把 Δ=4.45e-05 打印成"Δ=0.0000" | 改成 `%.4g` 格式 |
| "清洗表"缺位（存疑） | **书面回复**：本包把逐行原值放在 `work/data.json`（合同字段 `raw_snapshot` 指向它），`/app/output` 里不额外产"清洗表"。原因是本包**明确不做**清洗与插补（题目冻结任务与本题要求 4 都要求"不插补、不推断总体"），产一份"清洗后表"会与这个边界冲突。若下游必须要有分析用表，`results-table.csv`（分组描述统计）与 `work/data.json`（逐行原值）合起来已能重建 |
| `units_scope_honest` 偏弱（已登记单位的数据集里写错单位不报） | **未修，书面说明**：本包只登记了来源**逐列声明过**的量纲（Concrete 的 kg/m³、day、MPa；Iris 的 cm）。要判断"把 cm 写成 meters 是错的"需要一份可信的单位别名表，而**猜单位等价于伪造来源信息**，正是本题禁止的行为。因此保持"只拦越界声明、不猜单位对错"，并在 `rubric_coverage` 里把 `异常值` 一类的部分覆盖如实标 `partial` 而不是含糊成 covered |

---

# 第二轮复验（`V9`–`V10`）

第二份验收报告的「复验」节结论：8 条旧否决项**全部翻篇**（含 9 个变异测试，未发现假断言），
但新发现 2 条不通过。以下逐条处置。

## V10【最严重·上一轮修复自己引入】卡方 P 值用错分布 —— **已修**

**原缺陷**：`statsmath.chi_square` 的 p 写成 `betai(df/2, 0.5, df/(df+stat))` ——
这与同文件 `t_two_sided_p` 的公式**完全同形**，是 **t 分布双侧**，不是**卡方上尾**。
`[[10,20],[25,5]]`：χ²=15.428571 / df=1 → 包内给 `0.1587040025`，
正确值 `erfc(√(χ²/2))` = `8.5683e-05`，**差 1852 倍**。

**端到端后果**（比数值错更糟）：报正确 p → `blocked` + `p_value_recomputes` 硬伤 + rc2；
报复现 bug 的错 p → `status=ok` + rc0。也就是新加的 P 值门禁对卡方是**反向**的。

**改法**
- 新增 `gammap_series` / `gammaq_cf` / `gammaq`：**正则化不完全 Gamma**
  （级数 + Lentz 连分式，Numerical Recipes 6.2，纯标准库）。
- 新增 `chi2_upper_p(chi2, df) = Q(df/2, χ²/2)`，卡方检验改用它。
- `p_method` 从 `chi2_distribution_exact` 改成 **`chi2_upper_tail_exact`**，
  `p_note` 明写"卡方与 t 不是同一个分布，不要拿 t 双侧公式套"。

**顺手核了七种检验各自的 p 到底该用哪个分布**（lead 特别提醒的那件事），
并在断言 `V10d` 里把这张表**固定下来**，防止下一个检验再踩：

| 检验 | 分布 |
|---|---|
| `welch_t` / `student_t` | t **双侧** |
| `pearson_r` / `spearman_rho` | t **双侧**（由 t = r·√(df/(1−r²)) 得来） |
| `anova_oneway` | F **上尾** = I_{df2/(df2+df1·F)}(df2/2, df1/2) |
| `chi_square` | 卡方 **上尾** = Q(df/2, χ²/2) |
| `mann_whitney_u` | 穷举精确（n₁+n₂ ≤ 12 且无并列）/ 含并列校正的正态近似 |

**证明**：断言 `V10`（与闭式解 `erfc(√(χ²/2))` 差 < 1e-15，且与旧错公式差 > 1e-3）、
`V10b`（报**正确** p → rc0 + `p_value_recomputes` 通过 + `p_method=chi2_upper_tail_exact`）、
`V10c`（报**旧代码那个错** p → rc2 + 硬伤 + 相对偏差 > 100）、
`V10d`（七种检验分布对账 + 4 个卡方临界值 `χ²=3.8415/df1`、`5.9915/df2`、
`15.5073/df8`、`2/df2=exp(-1)` 全部对到 1e-12 内 + `Q(0.5,2)=erfc(√2)`）。

## V9【新发现·非本次引入】单例组崩溃 —— **已修**

**原缺陷**：任一组只有 1 例时，`analysis.md` 里 `s['sd']:.4g` 撞上 `sd=None` →
`TypeError`、rc=1；而且**崩之前已经写了一份 `result.json`，报 `status=partial` /
`failed_hard=[]`**，`analysis.md` 根本没生成 —— "崩了却留下一个看不出崩过的结果文件"。
（v1 同一行也崩，属旧缺陷，但正好落在题目考评的「样本量不足的识别与处置」上。）

**改法**
- **根因**：单例组的 `sd` 是**未定义**（不是 0，也不是缺失）。新增 `fmt()` 安全格式化，
  表格与 markdown 都把未定义值印成 `—` / `undefined(n=1)`，并在 markdown 里加一段
  「标准差不可计算」的明确说明。
- 新增硬核验 `single_member_group_handled`：判据来自**数据本身**（plan 的组内 n），
  不是 analysis 自报。组内 n<2 时，需要组内方差的检验（t / U / ANOVA / 相关 / 卡方）
  直接判死；`descriptive_only` 与不依赖组内方差的表述放行。
- `assumption_gate` 同步加理由："组内 n=1 的组 X：标准差未定义"。
- **兜底**：`main()` 外包一层 try/except —— 任何**未预期**异常都把 `result.json`
  **重写成失败记录**（`status=failed`、`reason=internal_error`、错误原文、
  traceback 尾部，并注明"同目录其他产物可能不完整，请勿采用"），
  而不是留下之前写下的乐观版本。rc=1。
- 顺带：`prep`/`assemble` 自身 stdout 改成 utf-8 + replace —— 窄编码控制台
  （Windows GBK）会把 `χ²` 这类符号打成 `UnicodeEncodeError`，让一个本来正确的运行
  变成 rc=1。这一次就是它先把卡方的正确路径打成 rc1，属于同一个"崩溃"家族。

**证明**：断言 `V9`（单例组 → **rc=2 而不是 rc=1**、stderr 无 traceback、
六个产物齐全、`analysis.md` 已生成）、`V9b`（`single_member_group_handled` 硬伤 +
门禁写明"标准差未定义"）、`V9c`（表格写 `undefined(n=1)`、markdown 写"不可计算"、
plan 的 sd 确实是 None）、`V9d`（`result.json` 是 `blocked` + 硬伤列全，不再是
`partial` + 空硬伤）、`V9e`（降级 `descriptive_only` → rc0，门禁不一刀切）、
`V9f`（未处理异常留下 `failed`/`internal_error` 失败记录，state 不是 `partial`）。

## 第二轮非阻塞问题（5 条）

| # | 问题 | 处置 |
|---|---|---|
| 1 | `ci_present` 对 ANOVA/卡方/相关仍"有数字即过"：正确的 ANOVA（只有 η²）被 blocked，随手写 `low=-1,high=1` 就 ok | **已修**：抽出一张 `CI_INAPPLICABLE_NOTE` 口径表，五种非均值差检验统一按"报了合法区间 → 过 / 没报但给了**与检验匹配**的效应量或口径说明 → 过 / 两者都没有 → 判死"处理。另加软核验 `effect_size_name_matches_test` 点名"换了检验名却沿用旧效应量口径"（如 ANOVA 报 Cohen's d）。证明：`NB1`（ANOVA 报 η² 不再判死且 detail 含"口径"）、`NB2`（口径不符被点名）、`NB3`（卡方什么都不给 → 仍判死） |
| 2 | `contract.py` 注释说"注入豁免"，实现与 `REVISIONS.md` 都说不豁免，`explicit` 是死代码 | **已修**：删掉 `explicit` 死代码，注释与实现统一为**不豁免**（理由保留在注释里）。`REVISIONS.md` 的 V8 节本来就是"不豁免"，现在三处一致 |
| 3 | `assumption_gate` 只读 `min_group_n`/`missing_rate`，analysis 自报 `normality_hint: ok=false` 不拦 | **已修**：门禁现在读 `("min_group_n", "missing_rate", "normality_hint")` 三项（`normality_hint` 未声明时不强求）。证明：`NB5` |
| 4 | 无 test 的分析仍可 `ok`，而写 `descriptive_only` 反而要声明假设（口径不一致） | **已修**：`assumptions_checked` 改成"只要 analysis 里有内容（有检验名或描述统计），两条假设就必须声明"，两种情况同规则。证明：`NB4` |
| 5 | 包自报 332,948 字节，实测 333,525 | **已修**：本轮改动后重新实测，`SUBMISSION.md` 写的是**实测值**（见该文件"包卫生"行），并在 `V-` 系列之外由 `O1` 一类机械断言之外的"包卫生"检查复核 |

