# 数据清洗（dataclean）R4 · 2026-12-19 晚—2026-12-20

**基线**：R3 package（171294，`ref-171294`，`repo-sync` 提交 `ea60f0e` 之前的 `c57a1f9`）
**当前包**：`bohrium/p2/dataclean`（30 文件，498,443 B）
**状态**：**已完成改动、自检、包体预检、repo-sync 同步与 dry-run；未提交真实 attempt（本轮到 5/5 的最后 1 笔仍留给 lead 复核后交）**。

## 0. 先看 171294 的分数（NEXT-TASK 要求先看再改）

- 平台 `GET https://play.bohrium.com/api/attempts/171294`（2026-12-20 查询）：**score = 72.0**，`status=scored`，`outcome=partial`，`final`，`createdAt=2026-12-19T15:18:39+00:00`，`updatedAt=2026-12-19T15:36:23+00:00`；`scoringDetails.summary = "Received and graded in full. Solid — refine for a more complete and rigorous solution."`
- 对照：`170498 = 69.0`（R2），`167605 = 66.6667`（R1），`160409 = 70.6667`（原始）；**171294 是当前历史最好（+1.33 over 170498，+1.33 over 原始 70.6667）**，但离前 5 线约 79 / 最高 83 仍有距离。
- `ledger.json` 已如实更新：dataclean `best_score: 70.6667 → 72.0`，`remaining=1`，`submitted_december=4`，`active_remaining_total` 仍为 10（未动其他题）；`_updated` 已记录。**没有新提交，没有消耗第 5 次额度。**

## 1. 对手公开配方逐条对照（§2.1 表）

| 对手能力项 | 我们做了没 | 证据 | 差在哪 / 判断 |
|---|---|---|---|
| UTF-16 post-decode audit | **已做（R3）** | `clean_prep._decode` + `clean_forensics` 先解码后审计；selftest `X1`（LE）/`X2`（BE）；R3 probe `utf16_bom` partial→ok；R4 回归仍 107/107 | 无本项缺口；UTF-16 解码后行号/证据按解码文本记，BOM 仍作为输入故障记录，不误报 NUL |
| zero-unit sentinel guard | **已做（R3）** | `clean_qc.check(..., is_missing=True)`；selftest `X5`；R3 probe `sentinel_blank_unit` 的 QC 单位违规 3→0，哨兵行 `qc_status=not_applicable` | 无本项缺口；缺失/哨兵保持 `value=null`，不伪造值 |
| **order-invariant dedup** | **R4 已落地（决策驱动）** | `clean_prep.row_fingerprint`（339）、`_measure_equal`（377）、`_dedup_suggestions`（468）、plan 的 `row_fingerprints`（1017）与 `dedup_suggestions`（1018）；`clean_assemble` 内容引用解析（689-745）；selftest `Y4`/`Y5`/`Y6`；R4 probe `dedup_before_suggestions=false`，打乱行序后 R3 的 D 编号互换/内容引用 rc=2，R4 `signatures_equal=true`、`normalized_equal=true`、内容指纹与 `keep=suggested/drop=all_others` 均 rc=0，非等价组 `all_others` 被 `merges_declared` 拒绝（rc=2） | **已实现“顺序无关的重复判定与内容等价清洗结果”**：`candidate_key`、内容指纹、等价判定、建议保留内容跨行序相同；用 `candidate_key`/指纹合并后 normalized `clean.json` 行完全一致。**仍未自动合并**（保持“不静默修改”政策）：不提供 decisions 时行全保留（C4）；`row_id`/物理行号仍按输入顺序（保留原行回溯），因此若要“连 row_id/行号也逐字节相同”则未做，报告不把这种口径写成已达成；`merge_safe=false` 的组不接受 `all_others` 简写 |
| **interval/pm affine safety** | **R4 已落地** | `clean_kit.convert_interval`（282，仿射 `f(x)=(ff*x+fo-to)/tf`）；`clean_prep` 拆分 ±/区间值内单位；`clean_assemble` 区间分支（926-998）写 `value_low/high/mid/plus`、`value_std_low/high/mid/plus`、`interval_affine_formula` 与 R02 变更记录；`conversion_recomputes` 支持区间重算（1205）；selftest `Y1`（°C 偏移、% 宽度缩放）、`Y2`（端到端不取中值）、`Y3`（25 °C→298.15 K） | 已把“区间/± 做单位换算时用仿射，不按点值简单缩放”落到 `clean.json` 可见字段/`pending`/`change_log`：`20–30 °C → 293.15–303.15 K`、`25 ± 1 °C → 297.15–299.15 K`（半宽 1，不是 24–26/点值）、`23.4 ± 0.5 % → 0.229–0.239 fraction`（半宽 0.005，不是 0.5）、`1.2–1.8 % → 0.012–0.018 fraction`；原 `value` 仍 `null`、`value_status=range_pending`，不取中值；R3 对同样输入只有 `value_std=null`/`unit_std` 目标单位、无标准界限字段（probe 已记录） |
| 5-state missing separation | **部分满足（本 R4 未改）** | `value_status` 现有 `ok / point_estimate / missing / missing_sentinel / non_numeric / range_pending`；空单元格→`missing`，`-999`/`n.d.`→`missing_sentinel`，文本→`non_numeric`，区间→`range_pending`；真实 0 走 `ok` | 与对手“五态（缺失/哨兵/无效/待裁决/真实零）”并非逐字同构：我们有 6 个状态且无独立“below detection limit/真实零”状态；`value=0` 不会被改成缺失，但报告未将 0 单列一态。**留作下一轮，不把已覆盖的三种混同说成五态齐全** |
| case-sensitive unit-column Decimal SI conversion | **未落地（部分）** | `clean_kit.UNITS`/`norm_unit_text` 保留单位大小写并对 `mM`/`mm` 等分别建表；换算用 Python `float`（`convert`/`convert_interval`），非 `Decimal`；R4 未改 | 大小写与常用 SI 前缀覆盖有限，且不是 Decimal 精确换算；本 R4 刻意不改换算核心，避免动正常样例哈希；标 **未验证/留作缺口** |
| leading-zero ID preservation | **已做（R3 探针）** | R3 probe `leading_zero_id`：输入 `"001"` 保持原样、status ok；`material` 按字符串保留 | 无本项缺口 |
| non-blocking QC audit | **已做（R3/R4）** | `clean_qc.check` 只读返回；`values_modified` 恒 0；越界/单位违规只进 `pending`；selftest `X5`、E 组；R3 probe `sentinel_blank_unit` QC 误报修复 | 无本项缺口；本轮未新增硬 QC 门槛 |
| **57L SKILL** | **只做对照实验，未砍文档** | 对照副本：`bohrium/tmp/dataclean-r4-2026-12-19/skill-exp/short-skill/`；完整 `SKILL.md` 242 行 / 24,941 B vs 57 行 / 4,747 B；除 `SKILL.md`（及被重写的自检报告）外 29 个文件与当前包 MD5 相同；57L 副本 selftest **107/107 rc=0**（`skill-exp/short-skill-selftest.json`），脚本/样例行为相同（脚本不读 SKILL） | 本机只能证明确定性脚本与资源合规不受 SKILL 长度影响，无法在本机模拟 DeepSeek Harness 的提示遵循/平台评分；**没有平台 A/B 分数证据**。因此**不直接替换/砍正式 SKILL.md**，正式包仍保留完整文档；若要试 57L，须 lead 批准并用第 5 次额度做平台 A/B，不能拿本实验当提分证据 |

## 2. 题面 / rubric 逐条对照（R4 更新）

| 维度/要求 | 现状（R4） | 证据 | 差距 / 风险 |
|---|---|---|---|
| 实际效果 40：任务完成度 15 | **已满足（边界形态扩大）** | R3 边界输入 + R4 区间/± 单位与顺序无关去重；selftest 107/107；3 个既有样例输出完全不变 | 隐藏 3 案是否含这些形态未验证；不承诺分数 |
| 实际效果 40：结果正确性 15 | **部分满足→R4 补强** | 仿射区间界限/公式（Y1/Y2/Y3）；`conversion_recomputes` 能重算区间；去重内容等价判定（Y4-Y6） | Decimal SI 换算、五态缺失细分未落地；区间不伪造点值；真实隐藏白板未对照 |
| 实际效果 40：结果完整性 5 | **已满足** | 清洗表/质量报告/变更/待确认/取证/工单/契约字段均在；R4 只在 range_pending 行增加区间字段，不改正常列集合（正常样例 9 文件逐字节相同） | 新增字段不在 `clean.csv` 固定列里，只进 `clean.json`/`pending.json`/`report.md`；避免破坏正常示例 schema |
| 实际效果 40：结果可核验性 5 | **已满足** | 每条区间换算有 R02 `change_log` + `formula`；`check_result.py` 仍 21 项；R4 probe 记录 before/after | 区间 `value_std` 仍 `null`（不取中值），需要下游使用 `value_std_low/high` 或显式 point estimate |
| 使用增益 25 | **未变/未有平台对照** | 确定性脚本 + 建议/merge 解析降低裁决波动；但本轮不提交、无平台 A/B | 禁止把“防边界”写成“提分”；缺少同条件基础 Agent 对照数据 |
| 创新增益 15 | **R4 增强** | 仿射区间换算（非点值缩放）+ 内容指纹/顺序无关去重建议 + 去重安全守卫 | 5-state/Decimal 仍缺；无独立 reviewer 复算 |
| 可靠体验 10 | **已满足/增强** | R3 UTF-16/分号/零单位；R4 打乱行序、区间温度/比例；无新硬门槛；正常样例不变 | `merge_safe=false` 的 `all_others` 会硬失败（刻意防误合并，只对新简写触发） |
| 生态贡献 10 | **已满足（文档同步）** | `SKILL.md`/`README.md`/`SUBMISSION.md`/`references/rules.md` 更新至 107 项与 R4 语义；30 文件 ≤50；总 498,443 B ≤2MB | SKILL 长度 242 行（对手 57L 仅观察，未砍） |
| GitHub +5 | **保持** | `GITHUB_URL.txt` 未动；repo-sync 包同步并推送（见 §5 提交号） | 无 |

## 3. 本 R4 改了什么（2 处有证据的核心改动 + 文档/测试）

### 改动 1：order-invariant dedup（内容指纹 + 顺序无关建议/合并解析）

- `scripts/clean_prep.py:339` `row_fingerprint(rec)`：对 `canonical` + `input` 做排序 JSON 的 SHA-256，不含 `row_id`/行号/输入顺序。
- `scripts/clean_prep.py:377` `_measure_equal(recs, K)`：比较候选组的值/单位等价；标量、`range`/`pm` 经 `convert_interval` 仿射比较；`ns/µs`、`mV/V` 等未入输出表的前缀单位只用于去重比较；含缺失/哨兵/非数值或值不等价 → `merge_safe=false`。
- `scripts/clean_prep.py:468` `_dedup_suggestions(rows, dup_candidates)`：按 `candidate_key` 排序输出建议，含 `equivalent`、`basis`、`merge_safe`、`suggested_keep(_fingerprint)`、`drop_fingerprints`、`rows` 的稳定性排序；只写 `work/plan.json`（1017-1018），不改原有 `duplicate_candidates` / 输出文件。
- `scripts/clean_assemble.py:689-745`：`merges` 支持 `candidate_key`（不只是 `candidate_id`）、`keep`/`drop` 用内容指纹、`keep:"suggested"` 和 `drop:["all_others"]`（仅 `merge_safe=true` 才展开；非等价组保留标记并由 `merges_declared` 报错，不静默合并）。
- 兼容性：原有 `candidate_id` + `Rxxx` decisions 完全不变；3 个既有样例 9 文件全部逐字节相同。

### 改动 2：interval/pm affine safety（仿射区间换算 + 可见标准界限）

- `scripts/clean_kit.py:282` `convert_interval(parsed, from_unit, to_unit)`：计算 `f(x)=(ff*x+fo-to)/tf = slope*x+intercept`；`range` 变换两端并保序；`pm` 变换中心 `f(c)`、半宽 `|slope|·d`（偏移不进入宽度）；返回 `(dict, formula)`。
- `scripts/clean_assemble.py:926-1089`：对 `range_pending` 行（不取中值）写：
  - 原单位：`value_low/high/mid/plus`
  - 标准：`value_std_low/high/mid/plus`、`unit_std` 目标单位、`interval_affine_formula`
  - `pending.json` 的 `range_value` 项加入 `interval` / `std_interval` / 仿射 action；R02 `change_log` 记 `value_std_interval`（带 from/to/formula），`conversion_recomputes` 增加区间重算（1205）
- `point_estimates` 的标量换算沿用 `K.convert` 的仿射公式（25 °C→298.15 K 已由 Y3 验证）；没有把区间/± 直接按点值缩放。
- 兼容性：`value_status=range_pending` 的普通行才会出现上述额外字段；既有 example 的 R006 是 `point_estimate`，faulty 的 R006 是 `non_numeric`，minimal 无区间，故正常样例哈希不变。

### 文档/测试

- `SKILL.md`：增加 `row_fingerprints`/`dedup_suggestions`、内容指纹/`candidate_key` 去重裁决方式、顺序无关说明、区间标准字段与仿射规则、Y 组；`README.md`、`SUBMISSION.md`、`references/rules.md`（R02/R04/R05）同步。
- `tests/selftest.py`：新增 **Y1–Y6**（详见 §6）；`tests/selftest-report.json` 更新为 107/107。

## 4. Before/after 证据

### 4.1 正常样例（对 R3 基线 `ref-171294`）

脚本 `bohrium/tmp/dataclean-r4-2026-12-19/compare_baseline.py`，结果 `.../normal-compare/compare-result.json`：`examples/case.json`、`examples/faulty/case.json`、`examples/minimal/case.json` 的 9 个输出文件（`clean.csv`/`clean.json`/`result.json`/`change_log.json`/`pending.json`/`faults.json`/`report.md`/`workorder_report.json`/`verification.json`）全部**逐字节 MD5 相同**，核心字段相同；`core_same=True`，无差异项。

| 样例 | `clean.csv` MD5（前后相同） | `result.json` MD5（前后相同） |
|---|---|---|
| `examples/case.json` | `0e86f84cea49391a3024a31ad3bd7bfe` | `40d478f1b5122cc40aec41d094efa1c8` |
| `examples/faulty/case.json` | `33babfbc1b964ed32f428fde794e6b56` | `3cdb4ff17d205c5384215938512a59b4` |
| `examples/minimal/case.json` | `6b3f39abcef754344df8cea016270ac5` | `2cefea6ac016bd63bb33122d4961d1ad` |

### 4.2 R4 探针（`bohrium/tmp/dataclean-r4-2026-12-19/probes/probe_r4.py`，结果 `probe-r4-results.json`）

**区间/± 仿射（`after-affine` vs `before-affine`）**：

| 行 | 输入 | R3 基线输出关键字段 | R4 输出关键字段 |
|---|---|---|---|
| R001 | `1.2–1.8 %` | `value=None`, `value_std=None`, `unit_std=fraction`, 无 `value_std_low/high`, pending 无 `std_interval` | `value=None`, `value_status=range_pending`, `value_std_low/high/mid/plus=0.012/0.018/0.015/0.003`, `unit_std=fraction`, `interval_affine_formula="f(x)=(0.01*x) / 1; [1.2,1.8] -> [0.012, 0.018]"` |
| R002 | `20–30 °C` | `value_std=None`, `unit_std=K`, 无标准界限 | `value_std_low/high=293.15/303.15 K`，`value_std_plus=5.0`，公式 `f(x)=(1*x + 273.15) / 1` |
| R003 | `25 ± 1 °C` | 同上（无标准界限） | `value_std_low/high=297.15/299.15 K`，`value_std_plus=1.0`（宽度不变，非按点值缩放） |
| R004 | `23.4 ± 0.5 %` | 同上（无标准界限） | `value_std_low/high=0.229/0.239 fraction`，`value_std_plus=0.005`（宽度按 0.01 缩放，非 0.5） |
| R005 | `25 ± 1 °C`（值内单位后缀） | — | 同样得到 `297.15/299.15 K`，`unit_repaired=""`（推断单位不改原始列） |

- `pending_has_std_interval`：R3 `False` → R4 `True`；`failed_hard` 两边均空；`status=partial` 因 `value_coverage` 软伤（区间未取中值，未伪造点值）。
- `affine_point`（`20–30 °C` + 声明 point estimate 25）：R3/R4 均 `value=25.0, unit=°C, value_std=298.15, unit_std=K, value_status=point_estimate`——说明标量仿射此前已正确，R4 补的是**区间/±** 路径。

**顺序无关去重（打乱行序 A/B）**：

- R3 基线：`plan` 无 `dedup_suggestions`；A 的 D 编号为 `D01 mapbi3|pce`、`D02 mapbi3|plifetime`、`D03 cspbi3|pce`，打乱后 B 变成 `D01 cspbi3|pce`、`D02 mapbi3|plifetime`、`D03 mapbi3|pce`；同一 `candidate_key`/指纹 decisions 在 R3 两序均 `asm_rc=2`（不认识内容引用）；按原始 `D01/R001/R002` 的 row-id decisions 在两序虽都 `rc=0`，但合并的是不同组（顺序敏感）。
- R4：`dedup_suggestions` 签名（`candidate_key`, `merge_safe`, `basis`, `suggested_keep_fingerprint`, `drop_fingerprints`）A/B **完全相同**；`sync`/`reverse` 两序内容指纹合并均 `asm_rc=0`、`status=ok`、`failed_hard=[]`，normalized `clean.json` 行（去 row_id/line 后按内容排序）**完全相同**（8 行输入 → 6→4 行，合并 2 组）；`keep=suggested` / `drop=all_others` 简写两序均 `rc=0`；非等价组（含 `range`/missing 的 `cspbi3|pce`）用 `all_others` 时 `asm_rc=2`、`failed_hard=["merges_declared"]`（不会误合并）。
- 建议内容示例：D01 `mapbi3|pce...` → `merge_safe=true`, `basis=exact_same_unit`, `suggested_keep_fingerprint=sha256:74b9...`；D02 `mapbi3|pllifetime...` → `merge_safe=true`, `basis=prefix_unit_equivalent`（35 ns = 0.035 µs），`suggested_keep_fingerprint=sha256:b6ce...`；`cspbi3|pce...` → `merge_safe=false`, `basis=contains_missing`。

### 4.3 57L SKILL 对照实验

- 正式 `SKILL.md`：242 行 / 24,941 B（未砍）。
- 实验副本 57 行 / 4,747 B：`skill-exp/short-skill/`；除 `SKILL.md` 与重写的自检报告外，29 个文件与当前包 MD5 相同；副本 `tests/selftest.py` 107/107 rc=0；脚本不读取 SKILL，故输出行为一致。
- 结论：**只观察、不采用**；缺少平台 A/B 与评分证据，不能证明 57L 会提分。

## 5. 最终读数

- **自检**：`D:\Python\python.exe tests\selftest.py --json tests\selftest-report.json`（包目录，`PYTHONDONTWRITEBYTECODE=1`）→ **107/107 通过，rc=0**；新增 Y 组：
  - `Y1` 区间/± 仿射换算单元测试（°C→K 偏移、%→fraction 宽度缩放）
  - `Y2` 区间/± 端到端输出：不取中值、保留原区间、标准界限/仿射公式、pending `std_interval`
  - `Y3` range 声明 point estimate 时标量仿射（25 °C → 298.15 K）
  - `Y4` 打乱行序后重复建议/指纹/等价判定完全一致
  - `Y5` 内容指纹合并（`candidate_key` + fingerprint）跨行序通过核验、清洗结果一致
  - `Y6` `keep=suggested` / `drop=all_others` 简写跨行序一致
- **包体预检**：**30 文件**，总字节 **498,443 B**，最大文件 `scripts/clean_assemble.py` **105,993 B**；全 UTF-8 文本、无 NUL/二进制、无符号链接、无 `__pycache__`；≤50 文件 / ≤500KB 单文件 / ≤2MB 总量全部通过。
- **正常样例**：§4.1 三例全部 9 文件逐字节相同（R3 基线 vs R4）。
- **repo-sync**：`repo-sync/p2/dataclean` 30/30 文件 MD5 与 `bohrium/p2/dataclean` 相同；包提交 **`aba2021`**（`p2: dataclean R4 order-invariant dedup + interval/pm affine safety`），报告/交接提交为本文推送后的最新 commit（见最终交接摘要）。
- **dry-run**：在 `bohrium/tmp/p2-trace` 执行一次 `playground submit ... --dry-run`（`bohrium/tmp/dataclean-r4-2026-12-19/dry-run.log`）：**rc=0**，`status=dry_run`，`bundle_bytes=110196715`，`bundle_sha256=05151e44e9c5ff66d72af8555fb029b6361408a29d28963649746af152511dfd`；未产生真实 attempt，未消耗第 5 次额度。
- **ledger**：仅将 dataclean 171294 的已出分 72.0 与 next goal 记入，未改额度/其他题；S06/G04 未动。

## 6. 这一版比 R3（171294 / c57a1f9）强在哪，为什么是可被评分的强

**可被评分的强**：R4 没有新增能把旧 ok 案例打死的本地硬门槛；它改变的是平台实际产出的字段与决策解析结果：

1. 对区间/± 输入（含温度偏移 `°C→K`、比例 `%→fraction`、值内单位后缀）平台输出不再只有 `value_std=null` + 目标 `unit_std`，而是给出仿射正确的 `value_std_low/high/mid/plus`、`interval_affine_formula`、可重算的 R02 变更和 pending 细节；同时 `value` 仍为 `null`，不伪造点值/中值。这直接进入“结果正确性/完整性/可核验性”。
2. 对重复记录，`plan.json` 给出稳定 `candidate_key`、内容指纹、等价依据和 `merge_safe`，`clean_assemble` 接受 `candidate_key`/指纹/`suggested` 合并写法；打乱行序后重复判定与 normalized 清洗结果一致，且非等价/含缺失组不会被 `all_others` 静默合并。这直接改变决策到 `clean.json`/`change_log.json`/核验结果的链路，不是只增加检查。

**不承诺必涨**：R4 依赖隐藏/实际案例包含区间/± 或重复记录/行序变化，当前只有 107 项自检、探针 before/after 和既有样例哈希证据，没有平台新分数；`5-state missing separation`、`case-sensitive unit-column Decimal SI conversion`、`57L SKILL` 未落地/未采纳。本条不把“防边界事故/保持正常样例不变”本身写成“提分”。

## 7. 未做 / 留给 lead

- 未提交真实 attempt；`remaining=1`，等 lead 复核后按 lead 指令提交（本包已 dry-run 通过）。
- 未采用 57L SKILL（只做对照实验；无平台 A/B 证据）。
- 未做 5-state 缺失细分与 Decimal SI 换算（会触及既有换算/状态口径和正常样例哈希；需另立轮次与基线许可）。
- 未改 S06、G04、其他题包、配额/active 计数；未改输出契约字段集合。
