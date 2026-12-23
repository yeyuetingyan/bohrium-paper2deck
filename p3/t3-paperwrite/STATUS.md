# STATUS · t3-paperwrite（返修版）

- 更新日期：2026-12-22
- 状态：**返修任务书七项已实施；本轮独立子代理盲验通过（返修轮最终结论：通过）；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-P3-REVISION-2026-12-22.md`。

## W4 增量（2026-12-23）

1. 新增 `scripts/trace_log.py`：每步写 `work/trace.jsonl`，自动记录 fail→ok 对应的 `recovered` 记录（含 raw_error/fix/rerun_reading）。
2. 新增 `scripts/rubric_contract.py`：17 个逐字中文评分字段，值由材料/草稿运行时复算并带 evidence_locator/assertion。
3. `pw_draft.py` 生成 `work/rubric_contract.json` 并记录 draft 轨迹；`pw_prep.py`/`pw_check.py`/`pw_assemble.py` 接入轨迹；`pw_assemble.py` 输出 `trace.jsonl`、`scoring_contract`、`trace`，报告新增评分字段与轨迹/恢复章节。
4. `pw_check.py` 检查数由 6 增至 8：新增 `scoring_contract_fields`（缺字段/值篡改指名中文名词）与 `trace_chain_complete`（步骤→产物/locator）。
5. 自检更新为 **32/32，rc=0**：新增评分契约/轨迹断言、真实失败→恢复（verified 冲突→修复→重跑）、缺失评分字段注入。

## 本轮新增 / 修改

1. 官方输出对齐：
   - `pw_draft.py` 保留章节层级（`level` → `##`/`###`/…）、图注/表注 `figures/tables`（保留给定 label+caption 编号）、`citation_format`；`manuscript.md` 可继续编辑。
   - `pw_check.py` 生成 `fact_consistency`：每个数值/单位/样本量/统计量 token 拆 `value/unit/fact_type` 并映射到首个包含它的材料/引文片段与 `source_locator{path,page,quote,...}`；DOI 从输入 citation/material 元数据登记（标 `verification_level=input_metadata_only`）；新增 `official_fact_table_complete` 检查。
   - `pw_assemble.py` 生成 `material_index`：每条材料显式 `supports`（claims/sections）、`redundancy`（显式+近似重复）、`conflict`（显式声明）、`missing`（available/reason）；`report.md` 增事实一致性表与材料索引，输出 `fact_consistency`/`material_index`/`figures`/`tables`/`citation_format`。
   - `pw_prep.py` 保留材料 `doi/conflict/redundant_with` 与全局 `conflicts`。
2. 新增 `EVIDENCE-GAIN.md` 与 `evidence-gain/`（`t3-gain.json` / `t3-base.json` / `t3-skill.json`）；新增 `scripts/gain_compare.py`（确定性无 Skill 基线，非平台分数）。
3. 新增 `examples/minimal/`（`README.md`、`case.json`、`task.md`、`materials.json`、`plan.json`、`sample_output.md`，显式标注 **示例，非正式案例结果**）。
4. 新增 `RUNBOOK.md`（完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表）。
5. `SKILL.md` 新增 `## 适用条件`、`## 异常处理`，Validation 计数更新为 28/28；`SUBMISSION.md` 补齐官方输出/增益/交付材料与“评审无需登录即可打开”链接；`README.md` 补返修版说明。
6. 自检：`tests/selftest.py` → **28/28 checks passed，rc=0**（新增官方事实表/材料索引/标题图注/引用格式断言）。
7. 增益对照结果（净变化）：红色未支持召回 **+100.0 pp**、not_verified 召回 **+100.0 pp**、误绿 **−3**、官方能力完成度 **+100.0 pp**；事实表 **+6 行**、材料索引 **+2 行**；人工返工 **−12 条**、重跑轮次 **−1**；墙钟 **+0.7191 s**。详见 `EVIDENCE-GAIN.md` 与 `evidence-gain/t3-gain.json`。
8. 包体预检（作者计数，最终 W4）：**32 文件，总 190,444 B，最大单文件 22,661 B（tests/selftest.py）**；无二进制扩展名、无 `__pycache__`、无符号链接，均 ≤ 上限。

## 已有盲验与三关

- 此前 R1/R2/R3/R4 盲验已通过：`bohrium\status\BLIND-T3-paperwrite-2026-12-22.md`（详见 R4 节）。
- 本轮返修后独立子代理盲验已通过（`## 返修轮盲验（2026-12-22）`，最终结论：通过；28/28 rc=0、盲验时点包体 30/166,444/19,578 与当时 STATUS 一致；章节层级/图注/引用格式、事实表、材料索引经独立夹具与注入/变异复验）。公开链接可未登录打开但内容仍是旧版，需 lead 发布 `repo-sync\p3\t3-paperwrite` 同步。
- 包体：≤50 文件 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / 无 `__pycache__` 全部通过。

## 已知边界

- 词面支持度（阈值 0.35）与数字出现性核验不等于语义正确性；同义改写/跨段推理/领域矛盾需人工复核；材料冲突/冗余只识别显式声明与近似重复文本。
- 不联网核验文献元数据/DOI；缺失页/数据/全文保持 `not_verified`；不输出 Word/PDF 排版。
- `gain_compare.py` 的 base 是本地确定性基线（非 LLM/平台分数）；Skill 墙钟明确慢于单函数基线。
- 未触碰 `repo-sync\`、`bohrium\p2\`；未执行任何提交。
