# EVIDENCE-GAIN · T2 citecheck（使用增益对照证据）

- 日期：2026-12-22
- 任务：`challenge-cbe96f01` / `bohrium\p3\t2-citecheck\`
- 结论口径：**同输入、同工具权限**下，`base`（确定性无 Skill 基线）与 `skill`（本包四步流水线）各跑一遍；以下数字来自可复跑脚本的实际输出，不引用平台评分。

## 1. 对照设置

| 项 | 内容 |
|---|---|
| 相同输入 | `examples/minimal/` 的 `case.json`、`task.md`、`manuscript.md`（3 条 claims：C1 支持、C2 编造 `S404`、C3 页码错位 p1 vs p2）与 `sources.json`（S1 1 页、S2 2 页全文） |
| Base 定义 | 确定性无 Skill 基线（`scripts/gain_compare.py::baseline`）：只要句中有 `[..]` 引用标记就判 `supported`，不查来源是否存在、不查页码/逐字引文/数字、不输出官方六类字段；不是 LLM 或平台分数复现 |
| Skill 定义 | 本包四步：`cite_prep.py → cite_verify.py → cite_check.py → cite_assemble.py` |
| 工具权限 | 同一 Python 3.14.6 解释器、仅标准库/包内脚本、读写同一临时输入输出目录、无网络 |
| 计时 | `time.perf_counter()`：base 为单函数，skill 为 4 个脚本子进程 |
| 可复跑命令 | 在包根目录：`python -B scripts/gain_compare.py --out-dir evidence-gain` |

## 2. 结果表（实际原始输出见 `evidence-gain/`）

| 维度 | 指标 | base | skill | 净变化 |
|---|---|---:|---:|---:|
| 质量 | 已知问题召回（C2 编造引用 + C3 页码错位，2 个） | 0/2（0.0%） | 2/2（100.0%） | **+100.0 pp** |
| 质量 | 有来源问题的定位召回（C3 的 page + 逐字 quote；C2 为编造引用，正确行为是不伪造 locator） | 0/1 | 1/1 | **+100.0 pp** |
| 质量 | 负面 claim 被误判为 supported | 2 | 0 | **−2** |
| 质量 | 混淆“引用存在”与“引用支持” | 2 | 0 | **−2** |
| 质量 | 官方字段完成度（位置/原文/判定/严重度/修改建议/类别/引用存在/引用支持/逐字引文等 10 字段 × 3） | 3/30（10.0%） | 30/30（100.0%） | **+90.0 pp** |
| 效率 | 墙钟耗时 | 0.0002 s | 0.6165 s | +0.6163 s |
| 效率 | 人工返工条目（缺字段+漏问题+误判支持+缺定位+概念混淆） | 34 | 0 | **−34 条** |
| 效率 | 需要的重跑轮次（按返工条目推导） | 1 | 0 | **−1 轮** |

- 原始输出：`evidence-gain/t2-gain.json`（指标与口径）、`evidence-gain/t2-base.json`（base 产物）、`evidence-gain/t2-skill.json`（skill 的 `result.json` 关键字段与 `checks`）。
- 质量净变化：**问题召回 +100.0 pp，定位召回 +100.0 pp，误判支持 −2，概念混淆 −2，字段完成度 +90.0 pp**。
- 效率净变化：**人工返工 −34 条，重跑轮次 −1；墙钟 +0.6163 s**。

## 3. 指标定义与诚实边界

- `issue_recall`：C2 必须 `issue_type=fabricated_citation`（`not_verified`、`citation_exists=false`）；C3 必须 `issue_type=page_mismatch`（`partially_supported`、`citation_exists=true`、`citation_supports=false`、`matched_page=2`、`cited_page=1`）；base 不产出 issue_type，按 0 计。
- `locator_recall_for_source_found_issues`：只对“来源真实存在”的问题 C3 计分（page=2 与逐字 quote 存在）；C2 为编造引用，没有 source locator 才是正确行为（`fabricated_issue_has_no_fake_locator=true`）。
- `task_completion`：每条 finding 检查 10 个官方字段键（`location/original_text/verdict/severity/suggestion/category/categories/citation_exists/citation_supports/verbatim_quote`）；base 只有 `verdict`（3/30），skill 30/30。
- 效率的 base 墙钟为纯函数实测；`needed_rerun_rounds` 由返工条目推导（0 返工=0 轮），不是平台重跑统计。
- **未验证**：不测真实 LLM base Agent、不同模型、平台隐藏案例、人工阅读耗时；不保证 skill 在所有输入上更快（墙钟明确更慢），只证明同输入下可复算问题召回/字段完整性与返工条目改善。

## 4. 复跑与原始路径

```powershell
# 在 bohrium/p3/t2-citecheck 下
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

原始输出文本（纯 UTF-8 JSON，无二进制）：
`evidence-gain/t2-gain.json`、`evidence-gain/t2-base.json`、`evidence-gain/t2-skill.json`。
