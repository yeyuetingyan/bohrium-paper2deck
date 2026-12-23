# STATUS · T4 trendscan（2026-12-23）

- 任务：`challenge-073af7d3` 研究前沿与趋势分析（科研调研赛道；`TASK-P3-WAVE2-INDEX-2026-12-23.md` / `TASK-T4-trendscan-2026-12-23.md`）
- 状态：**三轮盲验完成：技术项与包体通过，第三轮结论为有条件通过（唯一提交阻塞：GitHub 链接当前 404，需 lead 同步推送）；自检 18/18 rc=0；未提交（不得由作者提交）**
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

- **自检**：`tests/selftest.py` → **18/18 checks passed，rc=0**。
  - 夹具 A（正常）：prep/compute/check/assemble rc=0、status=ok、12/12 checks pass、四类产物（trends=2/topic_evolution=1/representative_works=1/gaps=1）、证据矩阵 9 行（含 record_screening）全部 `quote_verified`、合同字段根镜像、统计重算一致。
  - 夹具 B（边界：缺失+冲突+excluded 无 inclusion）：空文件 `materials/z_missing_notes.txt` 进入 `missing_inputs`，`uncertainty` 点名；冲突 `C1` 保留且证据逐字；`excluded[]` 的 `S1` 缺 `inclusion`/`source` 仍强制 excluded，不污染 2019 年度/`cathode` 主题统计；`status=partial`；检查全 pass。
  - 夹具 C（负向注入）：把 T1 引文 `18%` 改为 `19%` → `ts_check` rc=1、`ts_assemble` rc=2/`blocked`，点名 `evidence_locators_verbatim` 与 `T1`。
  - 变异：`REQUIRE_GAP_EXCLUSION=True` 改为 `False` 后，缺 `exclusion_evidence` 的 `G1` 夹具由 `gap_exclusion_evidence` 硬失败翻为 rc=0。
- **第一轮盲验发现已修**：`excluded[]` 强制 excluded；`result.json` 增加 `records` 全量纳排/比较字段，`evidence_matrix` 增加文献级 `record_id/title/year/year_basis/venue/citations/inclusion/reason/topics/comparison_fields` 及 `record_screening`/`conflict` 行；`conflicts_schema` 与 `evidence_locators_verbatim` 强制非空逐字证据；`stats_reproducible` 从原始 `records.json` 重算 normalized；`missing_inputs_flagged` 文档改为软失败→partial；`materials/README.md` 不再被跳过、缺 `case.json`/`task.md` 进入 `missing_inputs`；代表作/统计/纳排进入 `report.md`；`t4-skill.json` 已由当前代码重生成（4 个软检查 `hard=false`）。
- **增益对照**（确定性无 Skill 基线，非平台分数）：能力完成度 **+100.0 pp**、证据落点 **+100.0 pp**、三态标注 **+100.0 pp**、空白排除证据 **+100.0 pp**；人工返工 **−20 条**、重跑 **−1 轮**；墙钟 **+0.6406 s**（单次测量；base 0.0 s vs skill 0.6406 s）。
- **包体预检**：**25 文件 / 总 139994 B / 最大 18,705 B（evidence-gain/t4-skill.json）**；≤50 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / `__pycache__` 0 / 无二进制/符号链接/NUL/非 UTF-8。
- **官方五样对齐**：SKILL.md（含适用条件、异常处理）✔ · EVIDENCE-GAIN.md（可复跑命令+结果表+原始输出）✔ · RUNBOOK.md（含资源表）✔ · examples/minimal（显式标注示例）✔ · scripts + tests/selftest.py（rc=0、注入、变异）✔ · GITHUB_URL.txt（第一行链接）✔ · probe.md ✔ · SUBMISSION.md ✔。

## 已知边界与待办

- **三轮盲验**：`BLIND-T4-trendscan-2026-12-23.md`（初验，有条件通过并指出 excluded/矩阵/raw 等问题）→ `BLIND-T4-trendscan-2026-12-23-r2.md`（复审，第一轮必须项关闭，新指出 stats 未比较全部键等）→ `BLIND-T4-trendscan-2026-12-23-r3.md`（第三轮，18/18、25 文件、独立夹具 34/34、13 个统计键篡改 14 次全部硬失败、冲突空证据阻断；技术项通过）。三轮均未修改被审包、未提交。
- **剩余风险（第三轮）**：`stats_reproducible` 逐键比较 13 个 expect 键但不拒绝额外未知键；冲突“双方引文全部保留”为操作要求（代码要求至少一条非空逐字证据）；`case.json` 非法 JSON 时回退 `{}`；无材料时 `missing_inputs` 为空但下游 `corpus_has_docs` 阻断；未知 `output_contract` 键映射为 `result` 摘要；平台隐藏案例/真实 LLM 增益/平台容器未验证。
- **GitHub 链接**：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t4-trendscan` 第三轮匿名实测仍 404（仓库根/p3 页 200 但 p3 仅列 t1–t3）；需 lead 同步推送后未登录复测；本包不触碰 `repo-sync\`。
- GitHub 链接 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t4-trendscan` 当前匿名访问仍 404；需 lead 同步 `repo-sync` 并推送后以未登录窗口复测，本包不触碰 `repo-sync\`。
- 不联网、不自动判断语义/创新性；无文本层 PDF 只能标 `missing_inputs`；统计只对给定记录集成立；`conflicts` 强制非空逐字证据但不自动发现所有隐式矛盾；`topic_counts` 只统计有效年份纳入记录。
- 本包未触碰 `repo-sync\`、`bohrium\p2\` 与已交付 p3 包，未执行任何提交。
