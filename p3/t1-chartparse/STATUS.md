# STATUS · t1-chartparse（返修版）

- 更新日期：2026-12-22
- 状态：**返修任务书七项已实施；本轮独立子代理盲验通过（返修轮 R2 最终结论：通过）；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-P3-REVISION-2026-12-22.md`（依据 `FORENSICS-P3-2026-12-22.md`）。

## W4 增量（2026-12-23）

1. 新增 `scripts/trace_log.py`：每步写 `work/trace.jsonl`，自动记录 fail→ok 对应的 `recovered` 记录（含 raw_error/fix/rerun_reading）。
2. 新增 `scripts/rubric_contract.py`：17 个逐字中文评分字段（任务完成度/结果正确性/…/公开作品链接），值由运行时结果复算并带 evidence_locator/assertion。
3. `chart_extract.py` 生成 `work/rubric_contract.json` 并记录 extract 轨迹；`chart_prep.py`/`chart_check.py`/`chart_assemble.py` 接入轨迹；`chart_assemble.py` 输出 `trace.jsonl`、`scoring_contract`、`trace`，报告新增评分字段与轨迹/恢复章节。
4. `chart_check.py` 检查数由 9 增至 11：新增 `scoring_contract_fields`（缺字段/值篡改指名中文名词）与 `trace_chain_complete`（步骤→产物/locator）。
5. 自检更新为 **33/33，rc=0**：新增好图评分契约/轨迹断言、真实失败→恢复（坏标定→修复→重跑）、缺失评分字段注入。

## 本轮新增 / 修改

1. 官方字段对齐：
   - `chart_extract.py` / `chart_assemble.py` 新增：`axis_type`（linear/log/dual + `axis_types`）、x/y 轴 `tick_start`/`tick_interval`/`unit_magnitude`/`precision`/`resolution`、每点 `x_unit/y_unit/x_precision/y_precision/error_x/error_y/error_range`、`reading_state` 三态（图中直接可读/合理推断/无法确定）与 `reading_path`、`calibration_record`、`reading_states`。
   - `chart_assemble.py` 写出 `data.csv`（纯文本）并把 `structured_data`、`axes` 等放入 `result.json`；`chart_check.py` 新增三态/误差范围/精度/读取路径一致性校验（仍 9 项检查）。
2. 新增 `EVIDENCE-GAIN.md` 与 `evidence-gain/`（原始输出 `t1-gain.json` / `t1-base.json` / `t1-skill.json`）；新增 `scripts/gain_compare.py`（同输入同权限 base vs Skill，确定性无 Skill 基线，非平台分数）。
3. 新增 `examples/minimal/`（含 `README.md`、`case.json`、`task.md`、`reading.json`、`table1.csv`、`make_minimal_png.py`、`sample_output.md`，全部显式标注 **示例，非正式案例结果**）。
4. 新增 `RUNBOOK.md`（完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表）。
5. `SKILL.md` 新增 `## 适用条件`、`## 异常处理`，Validation 计数更新为 29/29；`SUBMISSION.md` 补齐官方字段/增益/交付材料与“评审无需登录即可打开”链接；`README.md` 补返修版说明。
6. 自检：`tests/selftest.py` → **29/29 checks passed，rc=0**（新增官方字段/三态/误差范围/`data.csv`/`unit_magnitude("min"/"ppm"/"µg/L"/"mV")` 断言）。
7. 增益对照结果（净变化）：完成度 **+100.0 pp**、数值召回 **+100.0 pp**、坏图召回 **+100.0 pp**、误判可读 **−1**；人工返工 **−25 条**、重跑轮次 **−1**；墙钟 **+1.0093 s**（base 0.0000 s vs skill 1.0093 s）。详见 `EVIDENCE-GAIN.md` 与 `evidence-gain/t1-gain.json`。
8. 包体预检（作者计数，最终 W4）：**34 文件，总 185,466 B，最大单文件 24,540 B（scripts/chart_extract.py）**；无二进制扩展名、无 `__pycache__`、无符号链接，均 ≤ 上限。

## 已有盲验与三关

- 此前 R1/R2/R3 盲验已通过：`bohrium\status\BLIND-T1-chartparse-2026-12-22.md`（详见 R3 节）。
- 本轮返修后独立子代理盲验已通过（`## 返修轮盲验（2026-12-22）` 与 `## 返修轮盲验 R2（2026-12-22）`，最终结论：通过；29/29 rc=0、盲验时点包体 32/160,530/23,200 与当时 STATUS 一致；unit_magnitude `min`/`ppm`/`µg/L`/`mV` 修复经独立夹具与变异复验，官方字段注入均被点名）。
- 包体：≤50 文件 / 单文件 ≤500KB / 总 ≤2MB / 纯文本 / 无 `__pycache__` 全部通过。

## 已知边界

- 读数语义正确性仍由 Agent 视觉阅读负责；脚本核验像素/刻度/颜色/三态/误差范围自洽，不做自动 OCR/曲线拟合。
- `gain_compare.py` 的 base 是本地确定性基线（非 LLM/平台分数），只能证明同输入下字段完整性/返工变化，不能外推为平台得分；Skill 墙钟明确慢于单函数基线。
- 未触碰 `repo-sync\`、`bohrium\p2\`；未执行任何提交。
