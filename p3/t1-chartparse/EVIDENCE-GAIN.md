# EVIDENCE-GAIN · T1 chartparse（使用增益对照证据）

- 日期：2026-12-22
- 任务：`challenge-f35e4ca5` / `bohrium\p3\t1-chartparse\`
- 结论口径：**同输入、同工具权限**下，`base`（无 Skill 的确定性朴素基线）与 `skill`（本包四步流水线）各跑一遍；以下数字均来自可复跑脚本的实际输出，不引用平台评分。

## 1. 对照设置

| 项 | 内容 |
|---|---|
| 相同输入 | `examples/minimal/` 的 `case.json`、`task.md`、`reading.json`、`table1.csv`，运行时生成的 `minimal_chart.png`，以及临时生成的 40×40 `bad_chart.png`（两张图都在同一 `/input`） |
| Base 定义 | 确定性无 Skill 基线（`scripts/gain_compare.py::baseline`）：直接 `pixel/10` 当 x/y，不做轴标定、不检查可读性/颜色/误差/单位/精度/三段状态/读取路径；不是 LLM 或平台分数复现 |
| Skill 定义 | 本包四步：`chart_prep.py → chart_extract.py → chart_check.py → chart_assemble.py` |
| 工具权限 | 同一 Python 3.14.6 解释器、仅标准库/包内脚本、读写同一临时输入输出目录、无网络 |
| 计时 | `time.perf_counter()` 包住各自执行；base 仅一个进程内函数，skill 为 4 个脚本子进程 |
| 可复跑命令 | 在包根目录：`python -B scripts/gain_compare.py --out-dir evidence-gain` |

## 2. 结果表（实际原始输出见 `evidence-gain/`）

| 维度 | 指标 | base | skill | 净变化 |
|---|---|---:|---:|---:|
| 质量 | 官方字段完成度（21 项：轴类型/刻度起点/间隔/单位量级 + 每点单位/精度/误差范围/三态/读取路径） | 0/21（0.0%） | 21/21（100.0%） | **+100.0 pp** |
| 质量 | 点位数值正确召回（2 点，轴刻度独立真值，容差 x±0.05/y±0.1） | 0/2（0.0%） | 2/2（100.0%） | **+100.0 pp** |
| 质量 | 不可读坏图召回（`bad_chart.png` 40×40） | 0/1 | 1/1 | **+100.0 pp** |
| 质量 | 坏图被误判为可读（false readable） | 1 | 0 | **−1** |
| 效率 | 墙钟耗时 | 0.0000 s（低于计时精度） | 0.8664 s | +0.8664 s（Skill 多跑 4 步） |
| 效率 | 人工返工条目（缺字段+错值+漏坏图+误判可读） | 25 | 0 | **−25 条** |
| 效率 | 需要的重跑轮次（按返工条目推导，0 返工=0 轮） | 1 | 0 | **−1 轮** |

- 原始输出：`evidence-gain/t1-gain.json`（指标与口径）、`evidence-gain/t1-base.json`（base 产物）、`evidence-gain/t1-skill.json`（skill 的 `result.json` 关键字段与 `checks`）。
- 质量净变化：**完成度 +100.0 pp，数值召回 +100.0 pp，坏图召回 +100.0 pp，误判可读 −1**。
- 效率净变化：**人工返工 −25 条，重跑轮次 −1；墙钟 +0.8664 s**（把可复算字段与校验交给脚本的代价；若计入人工返工，净效率仍为正）。

## 3. 指标定义与诚实边界

- `required_official_fields_present`：检查 skill 输出中的 5 个轴级字段（`axis_type`、x 轴 `tick_start/tick_interval/unit_magnitude`、y 轴 `unit_magnitude`）与每点 8 个字段（`x_unit/y_unit/x_precision/y_precision/x_error_range/y_error_range/reading_state/reading_path`）是否存在（允许 `null` 表示未报告，但字段键必须在）；base 输出对象没有这些字段，故为 0。
- `value_recall`：用输入 `reading.json` 的轴刻度独立做线性算术得到 2 个真值；容差 x±0.05、y±0.1；base 的 `pixel/10` 0/2，skill 2/2。
- `unreadable_recall`：同一 `/input` 放了合成 40×40 坏图；base 明示“全部图像视为可读”（`images_assumed_readable=2`），skill 将其列入 `uncertainty.unreadable_images` 且不给点。
- 效率的 base 墙钟因纯函数过短，四位小数显示为 0.0000 s；计时精度限制已如实记录。`needed_rerun_rounds` 是从返工条目推导的“还需几轮修正”，不是平台重跑统计。
- **未验证**：本对照不测真实 LLM base Agent、不同模型/温度、平台隐藏案例、人工阅读耗时；也不证明 skill 在所有图上都更快（墙钟明确更慢），只证明在相同输入下把三态/单位/误差/读取路径与坏图边界变成可复算输出，从而减少返工条目。

## 4. 复跑与原始路径

```powershell
# 在 bohrium/p3/t1-chartparse 下
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

原始输出文本（纯 UTF-8 JSON，无二进制）：
`evidence-gain/t1-gain.json`、`evidence-gain/t1-base.json`、`evidence-gain/t1-skill.json`。
