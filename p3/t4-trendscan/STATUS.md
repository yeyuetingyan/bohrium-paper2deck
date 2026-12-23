# STATUS · T4 trendscan（2026-12-23）

- 任务：`challenge-073af7d3` 研究前沿与趋势分析（科研调研赛道；`TASK-P3-WAVE2-INDEX-2026-12-23.md` / `TASK-T4-trendscan-2026-12-23.md`）
- 状态：**第四轮盲验完成并修复：r4 指出的自然中文绕过、`canonical_topic` 空回落、stale checks 与包体计数问题均已关闭；r4b 独立复核通过，自检 31/31 rc=0；公开链接已 200 但远端 README 仍旧版，需 lead 同步推送当前包；未提交（不得由作者提交）**
- 目录：`bohrium\p3\t4-trendscan\`

## 新增文件清单

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 主体（四条硬规矩 / 适用条件 / 四步流程 / 输入输出 / 异常处理 / Validation / Failure modes） |
| `EVIDENCE-GAIN.md` + `evidence-gain/t4-{base,skill,gain}.json` + `scripts/gain_compare.py` | 同输入对照证据与原始输出 |
| `RUNBOOK.md` | 完整调用、输入输出、关键方法、限制、失败处理、自查、资源表 |
| `examples/minimal/` | `README.md`、`sample_output.md`、`case.json`、`task.md`、`materials/notes.md`、`records.json`、`analysis.json`（**example，非正式案例结果**） |
| `scripts/` | `ts_common.py`、`ts_prep.py`、`ts_compute.py`、`ts_check.py`、`ts_assemble.py`、`gain_compare.py` |
| `tests/selftest.py` | 3 组自造夹具（含 excluded 无 inclusion 边界）+ 负向注入 + 变异 + 包体卫生 |
| `probe.md` | 官方题面评分维度与交付要求抄录 |
| `SUBMISSION.md` / `GITHUB_URL.txt` / `README.md` | 提交说明（含“评审无需登录即可打开”+链接）、链接文件、目录说明 |

## 验收结果

- **自检**：`tests/selftest.py` → **31/31 checks passed，rc=0**。
  - 夹具 A（正常）：prep/compute/check/assemble rc=0、status=ok、16/16 checks pass（12 硬 + 4 软）、四类产物（trends=2/topic_evolution=1/representative_works=3/gaps=1）、证据矩阵 11 行（含 record_screening）全部 `quote_verified`、合同字段根镜像、统计重算一致、`statistical_support`/`anti_pattern_guards`/`protocol_and_scope_present`/`representative_stage_coverage` 全过。
  - 夹具 A9（stale checks）：check 通过后改 `work/analysis.json` 的 `trend_basis` 再只跑 `ts_assemble.py` → rc=2/`stale_checks` 并点名 `analysis.json`。
  - 夹具 B（边界：缺失+冲突+excluded 无 inclusion）：空文件 `materials/z_missing_notes.txt` 进入 `missing_inputs`，`uncertainty` 点名；冲突 `C1` 保留且证据逐字；`excluded[]` 的 `S1` 缺 `inclusion`/`source` 仍强制 excluded，不污染 2019 年度/`cathode` 主题统计；`status=partial`；检查全 pass。
  - 夹具 C（负向注入）：把 T1 引文 `18%` 改为 `19%` → `ts_check` rc=1、`ts_assemble` rc=2/`blocked`，点名 `evidence_locators_verbatim` 与 `T1`。
  - 夹具 D（变异）：`REQUIRE_GAP_EXCLUSION=True` 改为 `False` 后，缺 `exclusion_evidence` 的 `G1` 夹具由 `gap_exclusion_evidence` 硬失败翻为 rc=0。
  - 反模式/统计注入（11 例）：`first_n_hits`/“前N条当前沿”、`keyword_frequency`、`alias_only`/“用新术语替换旧称”/空 `canonical_topic`、`highest_citations`/“被引次数最高”、`no_results`+“检索不到结果”/`evidence_gap`+“未检索到相关文献”、`reported` 统计篡改，分别被 `anti_pattern_guards`（`first_n_frontier`/`keyword_hotness_trend`/`term_rename_topic`/`highest_citations_rep`/`no_results_gap`）或 `statistical_support`（`reported_mismatch`）硬失败点名。
- **本轮新增（用户最新口径）**：新增 `statistical_support` 对趋势与空白逐条回算 `stats.json`（13 个统计键/指标），新增 `anti_pattern_guards` 将五种官方常见错误变成必红断言，新增 `protocol_and_scope_present` 与 `representative_stage_coverage` 硬门；`analysis_template.json`/`examples/minimal/analysis.json` 补齐 `trend_basis/stat_basis/canonical_topic/merge_basis/stage_basis/gap_basis`；自检由 18/18 扩至 31/31（含自然中文变体、stale checks）；增益对照 checks 更新为 16/16。
- **第四轮盲验（r4）发现与修复**：自然中文/英文变体绕过（“被引次数最高/引用次数最高/h-index 最高”、“未检索到相关文献/no result found”）已加入 `ANTI_PATTERN` 词面模式并回归；`canonical_topic=""` 不再回落 `topic`，直接硬失败；`ts_assemble.py` 新增 `checks.json.input_hashes` 校验，check 后改 work 必报 `stale_checks`；代表/阶段诊断细分；包体计数与文档更新。盲验确认 26/26 自检可从零复跑、自造夹具 16/16、13 条 `stat_basis` 回算一致、五种错误与统计篡改全部硬失败、两处定向变异可翻红；r4 未修改被审包、未提交。
- **第一轮盲验发现已修**：`excluded[]` 强制 excluded；`result.json` 增加 `records` 全量纳排/比较字段，`evidence_matrix` 增加文献级 `record_id/title/year/year_basis/venue/citations/inclusion/reason/topics/comparison_fields` 及 `record_screening`/`conflict` 行；`conflicts_schema` 与 `evidence_locators_verbatim` 强制非空逐字证据；`stats_reproducible` 从原始 `records.json` 重算 normalized；`missing_inputs_flagged` 文档改为软失败→partial；`materials/README.md` 不再被跳过、缺 `case.json`/`task.md` 进入 `missing_inputs`；代表作/统计/纳排进入 `report.md`；`t4-skill.json` 已由当前代码重生成（4 个软检查 `hard=false`）。
- **增益对照**（确定性无 Skill 基线，非平台分数）：能力完成度 **+100.0 pp**、证据落点 **+100.0 pp**、三态标注 **+100.0 pp**、空白排除证据 **+100.0 pp**；核验 **0/16 → 16/16**；人工返工 **−20 条**、重跑 **−1 轮**；墙钟 **+0.6382 s**（单次测量；base 0.0 s vs skill 0.6382 s，见 `evidence-gain/t4-gain.json`）。
- **包体预检（最终）**：**25 文件 / 总 172855 B / 最大 19,769 B（tests/selftest.py）**；≤50 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / `__pycache__` 0 / 无二进制/符号链接/NUL/非 UTF-8。
- **官方五样对齐**：SKILL.md（含适用条件、异常处理、五条硬规矩含五种反模式）✔ · EVIDENCE-GAIN.md（可复跑命令+结果表+原始输出）✔ · RUNBOOK.md（含资源表）✔ · examples/minimal（显式标注示例）✔ · scripts + tests/selftest.py（rc=0、注入、变异、反模式红断言）✔ · GITHUB_URL.txt（第一行链接）✔ · probe.md ✔ · SUBMISSION.md ✔。

## 已知边界与待办

- **盲验历史**：`BLIND-T4-trendscan-2026-12-23.md`（初验，有条件通过并指出 excluded/矩阵/raw 等问题）→ `BLIND-T4-trendscan-2026-12-23-r2.md`（复审，第一轮必须项关闭，新指出 stats 未比较全部键等）→ `BLIND-T4-trendscan-2026-12-23-r3.md`（第三轮，18/18、25 文件、独立夹具 34/34、13 个统计键篡改 14 次全部硬失败、冲突空证据阻断；技术项通过）→ `BLIND-T4-trendscan-2026-12-23-r4.md`（第四轮，26/26、25 文件/166264 B、自造夹具 16/16、13 条 stat_basis 回算一致、五种错误+自然变体+统计篡改全硬失败、两处变异翻红；指出 5 项缺口）→ `BLIND-T4-trendscan-2026-12-23-r4b.md`（聚焦复核，r4 所列 6 类缺口全部关闭：自然中文“被引次数/引用次数/h-index”命中 `highest_citations_rep`、`evidence_gap`+“未检索到/no result found”命中 `no_results_gap`、“前N条”命中 `first_n_frontier`、空 `canonical_topic` 不回落、stale checks 阻断；31/31）。r4b 另提非阻塞词面补充（引用量最高/h指数最高/没查到相关文献/前五条），作者已补入并重跑 31/31 与增益对照。五轮均未修改被审包、未提交。
- **剩余风险**：`anti_pattern_guards` 是枚举/词面模式/结构硬门，不等于领域语义判断（文档已明示）；`stats_reproducible` 逐键比较 13 个 expect 键但不拒绝额外未知键；冲突“双方引文全部保留”为操作要求（代码要求至少一条非空逐字证据）；`case.json` 非法 JSON 时回退 `{}`；无材料时 `missing_inputs` 为空但下游 `corpus_has_docs` 阻断；未知 `output_contract` 键映射为 `result` 摘要；平台隐藏案例/真实 LLM 增益/平台容器未验证。
- **GitHub 链接**：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t4-trendscan` 本轮匿名 `web_fetch` 已返回 200（不再 404），但公开 README 仍是旧版（无本轮统计/反模式/stale 增强）；需 lead 将当前包同步到 `repo-sync\p3\t4-trendscan` 并推送后复测；本包未触碰 `repo-sync\`。
- 不联网、不自动判断语义/创新性；无文本层 PDF 只能标 `missing_inputs`；统计只对给定记录集成立；`conflicts` 强制非空逐字证据但不自动发现所有隐式矛盾；`topic_counts` 只统计有效年份纳入记录。
- 本包未触碰 `repo-sync\`、`bohrium\p2\` 与已交付 p3 包，未执行任何提交。
