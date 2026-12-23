# EVIDENCE-GAIN · T4 trendscan（同输入对照证据）

- 日期：2026-12-23
- 任务：`challenge-073af7d3` 研究前沿与趋势分析
- 口径：同输入、同工具权限下，`base`（确定性无 Skill 基线）与 `skill`（四步流水线）各跑一遍；以下数字来自可复跑脚本，不引用平台分数。

## 1. 对照设置

| 项 | 内容 |
|---|---|
| 相同输入 | `examples/minimal/`：4 条纳入记录（2020–2023）+ 1 条排除记录 + `materials/notes.md`（4 段）；`analysis.json` 含 T1/T2、E1/E2、RP1–RP3、G1 与 uncertainty |
| Base 定义 | `scripts/gain_compare.py::baseline`：只输出 `top_items`（title/year）与一句 summary；不生成四类产物、证据矩阵、三态标签、空白排除证据或核验检查。**明确是确定性无 Skill 基线，不是 LLM/平台分数复现** |
| Skill 定义 | `ts_prep.py → ts_compute.py → ts_check.py → ts_assemble.py`（records/analysis 由 Agent 在中间步写入） |
| 工具权限 | 同一 Python 3.14.6、仅标准库/包内脚本、临时目录、无网络 |
| 计时 | `time.perf_counter()` 包住 base 函数与 skill 4 个子进程 |
| 复跑命令 | 包根目录：`python -B scripts/gain_compare.py --out-dir evidence-gain` |

## 2. 结果表（实际原始输出见 `evidence-gain/`）

| 维度 | 指标 | base | skill | 净变化 |
|---|---|---:|---:|---:|
| 质量 | 官方能力覆盖（趋势/演化/代表作/空白/证据矩阵/不确定性，6 项） | 0/6（0.0%） | 6/6（100.0%） | **+100.0 pp** |
| 质量 | 证据落点召回（T1/T2/E1/RP1/G1，逐字核验） | 0/5 | 5/5 | **+100.0 pp** |
| 质量 | 三态标注完成（8 个产品条目均有合法三态） | 0/8 | 8/8 | **+100.0 pp** |
| 质量 | 空白排除证据（G1 的 `exclusion_evidence`） | 0/1 | 1/1 | **+100.0 pp** |
| 质量 | 核验 checks 通过数（含统计回算与五种反模式硬门） | 0/16 | 16/16 | **+16** |
| 效率 | 墙钟耗时（单次测量） | 0.0000 s（纯函数，低于计时精度） | 0.6382 s | +0.6382 s |
| 效率 | 人工返工条目（缺能力+缺证据+缺三态+缺排除证据） | 20 | 0 | **−20 条** |
| 效率 | 需要的重跑轮次（按返工条目推导） | 1 | 0 | **−1 轮** |

- 原始输出：`evidence-gain/t4-gain.json`（指标/口径）、`evidence-gain/t4-base.json`（base 产物）、`evidence-gain/t4-skill.json`（skill 结果摘要与证据矩阵）。
- 净变化摘要：**完成度 +100.0 pp、证据落点 +100.0 pp、三态 +100.0 pp、空白排除证据 +100.0 pp；返工 −20 条、重跑 −1 轮；墙钟 +0.6382 s（单次测量，会随环境波动）**。
- Skill 独有的统计/反模式硬门（base 均无）：`statistical_support` 对趋势与空白的每条 `stat_basis` 回算 `stats.json`；`anti_pattern_guards` 阻断前 N 条、关键词热度、换术语、总被引、“没检索到”五种官方常见错误；`protocol_and_scope_present` 检查检索/切片口径；`representative_stage_coverage` 检查阶段覆盖。

## 3. 指标定义与诚实边界

- `official_capability_completion` 6 项：`trends`/`topic_evolution`/`representative_works`/`gaps` 非空、`evidence_matrix` 非空、`uncertainty` 非空；base 对象没有这些字段，0/6。
- `evidence_locator_targets`：T1/T2/E1/RP1/G1 每个在 `evidence_matrix` 至少有一行且 `quote_verified=true`；base 无证据矩阵，0/5。
- `three_state_labels`：统计 skill 四类产品所有 8 个条目的 `state` 是否属于 `directly_supported`/`reasonable_inference`/`cannot_determine`；base 无产品对象，0/8。
- `gap_exclusion_evidence`：G1 在矩阵中存在 `product=gap_exclusion` 且逐字核验通过的行；base 无此概念，0/1。
- 效率的 base 墙钟因纯函数过短显示 0.0000 s；返工条目与重跑轮次是按缺失项推导的本地指标，不是平台重跑统计。墙钟为当次单次测量（0.6382 s），不可逐位复现。
- **未验证**：本对照不测真实基础 Agent/LLM、不同模型/温度、平台隐藏案例、人工写作质量；不证明 skill 在所有输入上更快或平台得分更高；墙钟上 skill 明确慢于单函数基线。三包/平台对照的正式公平实验仍应由平台进行。

## 4. 复跑与原始路径

```powershell
# 在 bohrium/p3/t4-trendscan 下
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

原始文本 JSON：`evidence-gain/t4-gain.json`、`evidence-gain/t4-base.json`、`evidence-gain/t4-skill.json`。
