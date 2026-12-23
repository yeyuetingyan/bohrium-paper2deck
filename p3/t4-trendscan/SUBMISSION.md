# SUBMISSION · T4 研究前沿与趋势分析（trendscan）

## 好任务

科研人员判断一个方向“现在做到哪、往哪走、哪里还空着”，需要把跨年份、跨主题的文献放在一起看产出变化、主题迁移、阶段代表作与未解问题，并能把每个判断回链到原文。通用 Agent 常把检索前几条当“前沿”、把关键词热度当趋势、把“没检索到”当研究空白。本题要求在给定材料上交付时间趋势、主题演化、代表性工作、研究空白四类可检查产物与证据矩阵，并区分材料事实/合理推断/无法确定。

## 好作品

- 入口：`SKILL.md` 规定四步流程与五条硬规矩：四类产物齐全且趋势/空白有 `stat_basis`、证据逐字落点、三态标注、空白必须有排除证据、五种官方常见错误必红；`## 适用条件`/`## 异常处理` 覆盖材料缺失、年份缺失、引文不符、证据冲突、统计依据不符、反模式、空白缺排除证据与阶段代表作覆盖。
- 脚本：`ts_prep.py` 盘点材料/切段/hash/缺失输入；`ts_compute.py` 由纳排记录计算年度分布、主题×年份、增长与阶段；`ts_check.py` 独立 16 项检查（12 硬 + 4 软，含 `statistical_support` 逐条回算、`anti_pattern_guards` 五种常见错误红断言、`protocol_and_scope_present`、`representative_stage_coverage`、证据逐字回原文、空白排除证据、代表作依据）；`ts_assemble.py` 输出 `result.json`（合同字段在根上）、`evidence_matrix.csv/json`、四类产物 JSON 与 `report.md`。
- 输入/输出：输入 `/input/case.json`、`task.md`、`materials/*`；中间 `work/corpus.json`、`work/records.json`、`work/analysis.json`、`work/stats.json`、`work/checks.json`；最终 `/app/output/` 8 个文件（`result.json`、`evidence_matrix.csv/json`、四类产物 JSON、`report.md`）。`result.json` 含 `records` 全量纳排/比较字段，`evidence_matrix` 带文献级纳排理由与比较字段，所有年份/主题/证据/三态都带可复核字段。
- 配套：`RUNBOOK.md`（调用/输入输出/关键方法/适用场景/限制/失败处理/自查/资源表）、`EVIDENCE-GAIN.md`（同输入对照可复跑）、`examples/minimal/`（**example，非正式案例结果**）、`probe.md`（官方评分表抄录）。

## 好效果

- 自检 `tests/selftest.py`：**31/31 checks passed，rc=0**。自造 3 组夹具：正常 4 产物（rc=0/status=ok/16 checks pass）、缺失+冲突+`excluded[]` 无 `inclusion` 边界（空文件进 `missing_inputs`、uncertainty 点名、冲突 C1 保留且逐字核验、排除记录 S1 不污染 2019 统计、status=partial）、引文篡改与缺空白排除证据（点名 `evidence_locators_verbatim`/`T1` 与 `gap_exclusion_evidence`/`G1`）；另含 11 个反模式/统计注入（含自然中文“前N条/被引次数最高/未检索到”、空 `canonical_topic`、统计值篡改），均被 `anti_pattern_guards`/`statistical_support` 硬失败点名；stale checks 注入（check 后改 `analysis.json` 只跑 assemble）被 `stale_checks` 拦截；变异测试把 `REQUIRE_GAP_EXCLUSION` 改为 False 后同一夹具由失败转通过，证明断言非永绿。
- 同输入对照（`EVIDENCE-GAIN.md`，确定性无 Skill 基线，非平台分数）：官方能力覆盖 **+100.0 pp**、证据落点召回 **+100.0 pp**、三态标注 **+100.0 pp**、空白排除证据 **+100.0 pp**；核验通过 **0/16 → 16/16**；人工返工 **−20 条**、重跑 **−1 轮**；墙钟为单次测量开销（见 `evidence-gain/t4-gain.json` 与 `EVIDENCE-GAIN.md`）。原始输出在 `evidence-gain/t4-{base,skill,gain}.json`。
- 边界与可靠性：`ts_prep.py` 对空/不可读/无解析 PDF 记 `missing_inputs`；`ts_assemble.py` 对硬伤给 `status=blocked` + rc=2，不把未完成写成完成；`report.md` 显式列冲突/缺失/不确定性。
- 已知限制：不联网、不自动判断语义/创新性；无文本层 PDF 无法读时只标缺失；统计只对给定记录集成立，不外推领域总体；详见 `RUNBOOK.md`。

## 公开作品链接

**评审无需登录即可打开：** https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t4-trendscan

（需 lead 将本包同步到 `repo-sync\p3\t4-trendscan` 并推送；本包作者未修改 `repo-sync\`，未执行任何提交。）
