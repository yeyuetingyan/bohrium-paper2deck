# EVIDENCE-GAIN · T5 annotation（同输入对照证据）

- 日期：2026-12-23
- 任务：`challenge-c050aaed` 阅读批注与知识沉淀
- 口径：同输入、同工具权限下，`base`（确定性无 Skill 基线）与 `skill`（五步流水线）各跑一遍；以下数字来自可复跑脚本，不引用平台分数。

## 1. 对照设置

| 项 | 内容 |
|---|---|
| 相同输入 | `examples/minimal/`：合成论文（页 1–3）+ 6 条批注（highlight/underline/margin/handwriting + 重复 A6）+ 重复文件 `article_copy.md` + 2 条知识条目/3 claims/1 关联 + 目录/权限/来源元数据 + 操作记录/replay + 检索 query `encapsulation 82%` |
| Base 定义 | `scripts/gain_compare.py::baseline`：只返回纯文本 quote snippets；没有结构化批注类型/颜色、知识条目、证据落点、重复标记或检索索引。**明确是确定性无 Skill 基线，不是 LLM/平台分数复现** |
| Skill 定义 | `an_prep.py → an_build.py → an_check.py → an_assemble.py → an_search.py`（Agent 在 prep 后写 `work/notes.json`） |
| 工具权限 | 同一 Python 3.14.6、仅标准库/包内脚本、临时目录、无网络 |
| 计时 | `time.perf_counter()` 包住 base 函数与 skill 5 个子进程 |
| 复跑命令 | 包根目录：`python -B scripts/gain_compare.py --out-dir evidence-gain` |

## 2. 结果表（实际原始输出见 `evidence-gain/`）

| 维度 | 指标 | base | skill | 净变化 |
|---|---|---:|---:|---:|
| 质量 | 官方能力覆盖（文件清单/批注类型/条目证据/关联/重复/版本差异/目录权限来源/闭环操作记录/replay/检索，10 项） | 0/10（0.0%） | 10/10（100.0%） | **+100.0 pp** |
| 质量 | 批注类型召回（highlight/underline/margin/handwriting，4 类） | 0/4 | 4/4 | **+100.0 pp** |
| 质量 | 知识条目证据召回（C1/C2/C3 逐字核验） | 0/3 | 3/3 | **+100.0 pp** |
| 质量 | 重复组标注（重复批注组 + 重复文件组，2 组） | 0/2 | 2/2 | **+100.0 pp** |
| 质量 | 检索 Top-1 命中（query=encapsulation 82% → K1） | 0/1 | 1/1 | **+100.0 pp** |
| 质量 | 核验 checks 通过数（含覆盖/版本/操作记录/闭环硬检查） | 0/18 | 18/18 | **+18** |
| 效率 | 墙钟耗时（单次测量） | 0.0000 s（纯函数，低于计时精度） | 1.2444 s | +1.2444 s |
| 效率 | 人工返工条目（缺能力+缺类型+缺证据+缺重复+缺检索） | 20 | 0 | **−20 条** |
| 效率 | 需要的重跑轮次（按返工条目推导） | 1 | 0 | **−1 轮** |

- 原始输出：`evidence-gain/t5-gain.json`（指标/口径）、`evidence-gain/t5-base.json`（base 产物）、`evidence-gain/t5-skill.json`（skill 结果摘要、批注、条目、重复、闭环、library_manifest、operation_log 与检索输出）。
- 净变化摘要：**能力覆盖 +100.0 pp、批注类型 +100.0 pp、条目证据 +100.0 pp、重复组 +100.0 pp、检索命中 +100.0 pp；返工 −20 条、重跑 −1 轮；墙钟 +1.2444 s（单次测量，会随环境波动）**。

## 3. 指标定义与诚实边界

- `official_capability_completion` 10 项：file inventory、带类型/颜色的批注、带证据条目、关联、重复标记、版本差异、目录/权限/来源元数据、闭环与操作记录、replay 记录、检索索引存在；base 没有这些结构，0/10。
- `annotation_type_recall`：输出批注中覆盖 highlight/underline/margin/handwriting 的类型数；base 无类型字段，0/4。
- `entry_evidence_recall`：C1/C2/C3 每条 claim 有证据且全部 `quote_verified`；base 无条目，0/3。
- `duplicate_group_flags`：输出 `duplicates` 同时覆盖 `annotation_duplicate`（A3/A6）与 `file_duplicate`（article.md/article_copy.md）；base 无重复标记，0/2。
- `search_top_hit`：`an_search.py --query "encapsulation 82%"` 的命中含 K1；base 无索引，0/1。
- 效率 base 墙钟因纯函数过短显示 0.0000 s；返工/重跑为按缺失项推导的本地指标，不是平台重跑统计。墙钟为当次单次测量（1.2444 s），不可逐位复现。
- **未验证**：不测真实基础 Agent/LLM、不同模型/温度、平台隐藏案例、人工修改量实测；不证明 skill 在所有输入更快或得分更高；墙钟上 skill 明确更慢。缺失/冲突/版本差异/复跑篡改边界行为由 `tests/selftest.py` 覆盖并在 `STATUS.md` 报告，未纳入本对照数值。

## 4. 复跑与原始路径

```powershell
# 在 bohrium/p3/t5-annotation 下
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

原始文本 JSON：`evidence-gain/t5-gain.json`、`evidence-gain/t5-base.json`、`evidence-gain/t5-skill.json`。
