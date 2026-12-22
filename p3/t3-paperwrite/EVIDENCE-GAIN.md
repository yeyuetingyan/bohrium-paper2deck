# EVIDENCE-GAIN · T3 paperwrite（使用增益对照证据）

- 日期：2026-12-22
- 任务：`challenge-308a6fdc` / `bohrium\p3\t3-paperwrite\`
- 结论口径：**同输入、同工具权限**下，`base`（确定性无 Skill 基线）与 `skill`（本包四步流水线）各跑一遍；以下数字来自可复跑脚本的实际输出，不引用平台评分。

## 1. 对照设置

| 项 | 内容 |
|---|---|
| 相同输入 | `examples/minimal/` 的 `case.json`、`task.md`、`materials.json`、`plan.json`：C1 supported、C2 数字 90% 无来源（应红）、C3/C4 缺页（应 not_verified）、Figure 1/Table 1 与 `[S1, p. 2]` 引用格式 |
| Base 定义 | 确定性无 Skill 基线（`scripts/gain_compare.py::baseline`）：把 plan 段落直接渲染成纯文本，并把所有 claim 标 `supported`；不做数字/证据核验，不输出事实一致性表与材料索引，不保留子标题/图注；不是 LLM 或平台分数复现 |
| Skill 定义 | 本包四步：`pw_prep.py → pw_draft.py → pw_check.py → pw_assemble.py` |
| 工具权限 | 同一 Python 3.14.6 解释器、仅标准库/包内脚本、读写同一临时输入输出目录、无网络 |
| 计时 | `time.perf_counter()`：base 为单个函数，skill 为 4 个脚本子进程 |
| 可复跑命令 | 在包根目录：`python -B scripts/gain_compare.py --out-dir evidence-gain` |

## 2. 结果表（实际原始输出见 `evidence-gain/`）

| 维度 | 指标 | base | skill | 净变化 |
|---|---|---:|---:|---:|
| 质量 | 红色未支持论断召回（C2 数字缺失，1 个） | 0/1 | 1/1 | **+100.0 pp** |
| 质量 | `not_verified missing_page` 召回（C3/C4，2 个） | 0/2 | 2/2 | **+100.0 pp** |
| 质量 | 把负面/缺证 claim 误标 `supported`（false green） | 3 | 0 | **−3** |
| 质量 | 官方能力完成度（事实表/DOI/样本量/材料索引/标题图注/引用格式，6 项） | 0/6（0.0%） | 6/6（100.0%） | **+100.0 pp** |
| 质量 | 事实一致性表行数（数值/单位/样本量/DOI 来源落点） | 0 | 6 | **+6 行** |
| 质量 | 材料索引行数（含 supports/redundancy/conflict/missing） | 0 | 2 | **+2 行** |
| 效率 | 墙钟耗时 | 0.0000 s（低于计时精度） | 0.4519 s | +0.4519 s |
| 效率 | 人工返工条目（缺官方能力+漏红+漏 not_verified+误绿） | 12 | 0 | **−12 条** |
| 效率 | 需要的重跑轮次（按返工条目推导） | 1 | 0 | **−1 轮** |

- 原始输出：`evidence-gain/t3-gain.json`（指标与口径）、`evidence-gain/t3-base.json`（base 产物）、`evidence-gain/t3-skill.json`（skill 的 `result.json` 关键字段）。
- 质量净变化：**红色召回 +100.0 pp，not_verified 召回 +100.0 pp，误绿 −3，官方能力完成度 +100.0 pp；事实表 +6 行，材料索引 +2 行**。
- 效率净变化：**人工返工 −12 条，重跑轮次 −1；墙钟 +0.4519 s**。

## 3. 指标定义与诚实边界

- `red_unsupported_recall`：真值为 C2，要求 `claim.status=unsupported` 且 `severity=red`（原因 `number_not_in_materials`）；base 全部判 supported，0/1。
- `not_verified_missing_page_recall`：真值为 C3/C4，要求 `status=not_verified` 且原因含 `reason=missing_page`；base 0/2。
- `official_capability_completion` 6 项：① `fact_consistency` 行字段齐（`claim_id/fact_type/value/unit/status/source_locator`）；② 含 DOI 来源落点；③ 含 `n = 40` 样本量来源落点；④ `material_index` 每行含 `supports/redundancy/conflict/missing`；⑤ 稿件保留 `### Limitations`、`**Figure 1.**`、`**Table 1.**`；⑥ `citation_format` 保留 `[S1, p. 2]`。base 全无，skill 6/6。
- 效率的 base 墙钟因纯函数过短，四位小数显示为 0.0000 s；`needed_rerun_rounds` 由返工条目推导，不是平台重跑统计。
- **未验证**：不测真实 LLM base Agent、不同模型、平台隐藏案例、人工写作质量/语义评价；不保证 skill 在墙钟更快（明确更慢），只证明同输入下可复算的红色/not_verified 边界、事实表与材料索引完整性和返工条目改善。

## 4. 复跑与原始路径

```powershell
# 在 bohrium/p3/t3-paperwrite 下
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

原始输出文本（纯 UTF-8 JSON，无二进制）：
`evidence-gain/t3-gain.json`、`evidence-gain/t3-base.json`、`evidence-gain/t3-skill.json`。
