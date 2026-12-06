---
name: paper-multidoc-compare
description: 把同一研究问题下的多篇论文做成可逐格对照的比较矩阵——统一字段、每格绑定 source_document_id 与 paragraph_id、逐格引文回原文核验，并先做可比性体检（任务/指标/单位/材料/污染物/预算）再决定能否定量合成；不可比与未报告的条目全部保留。当任务要求"多文档比较""论文对比表""方法矩阵""结论冲突归因""跨文档证据"时使用。
---

# paper-multidoc-compare

## 两条硬规矩（先读）

1. **一个单元格 = 一个值 + 一篇文档 + 一段原文**。没有 `source_document_id` 与 `paragraph_id` 的单元格不算数；`quote` 必须能在该段逐字找到。
2. **先体检、再比较、后合成**。任务 / 指标 / 单位 / 材料 / 污染物 / 预算 六个维度没查完，不许把数字汇总；查完发现不一致，就并列 + 写归因，**不许悄悄取平均**。

## 何时触发

- 同一个研究问题下有多篇论文，要做对比表 / 方法矩阵 / 证据卡片 / 整合报告
- 需要判断"这几篇的结论到底一致还是冲突，冲突来自哪里"
- 需要一张能被别人抽样复核的比较表

## 输入

- `/input/comparison-workorder.json`（或 `workorder.json` / `case.json`）：工单，含**字段表**与**输出合同**
- 语料：`/input/corpus/`、`/input/materials/` 或工单里列出的文档路径（`.md` / `.txt` / `.json`）
- 实测输入文件与原论文是唯一事实依据；**不依据标签猜内容**

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/compare_prep.py`

```bash
python scripts/compare_prep.py --input /input --out /app/work
```

产出 `work/plan.json`（工单字段、输出合同、文档清单与段数、候选数值）、`work/corpus.json`（逐段正文，`p001` 起编号）。

### 第 2 步：Agent 填矩阵

写 `work/matrix.json`：

```json
{
  "cells": [{"field": "value", "paper": "D01", "value": "92", "unit": "%",
             "source_document_id": "D01", "paragraph_id": "p002",
             "quote": "反应 60 min 后降解率达到 92%"}],
  "comparisons": [{"metric": "value", "papers": ["D01", "D02"],
                   "verdict": "partially_comparable",
                   "dims_checked": ["task","metric","units","material","pollutant","budget"],
                   "cause": "condition", "note": "水体系不同，只能并列不能合并"}],
  "noncomparable": [{"paper": "D03", "field": "value", "why": "PEC 与 PC 不同任务"}],
  "unreported": [{"paper": "D01", "field": "budget", "why": "原文未报告成本"}]
}
```

规则：

| 要求 | 说明 |
|---|---|
| 每篇文档都要出现 | 出现在 `cells` 里，或出现在 `noncomparable` / `unreported` 里 —— 不许静默丢掉一篇 |
| 定量指标必须体检 | 凡是在 ≥2 篇论文上有数值的字段，都要一条 `comparisons`，`dims_checked` 必须六维齐全 |
| 结论只有三种 | `comparable` / `partially_comparable` / `not_comparable` |
| 非 `comparable` 必须归因 | `cause` ∈ dataset / condition / unit / material / metric_definition / budget / population / unreported |
| 数值单元格带单位 | 有数字就要有 `unit`（除非该字段本身无量纲） |
| 化学式里的数字不算数值 | `TiO2`、`Na2SO4`、`P25` 这类只核验带单位的量与小数 |

### 第 3 步：`scripts/compare_assemble.py`

```bash
python scripts/compare_assemble.py --work /app/work --out /app/output
```

产出 `result.json`（含工单要求的合同字段，根上镜像）、`matrix.csv`、`report.md`、`verification.json`。

## Validation（十项，脚本执行并逐条落盘）

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `cells_present` | 至少有一个单元格 | 硬 |
| `docs_covered` | 每篇语料文档都进矩阵或进不可比/未报告 | 硬 |
| `fields_in_schema` | 单元格字段必须在工单字段表内 | 硬 |
| `cells_sourced` | `source_document_id` 与 `paragraph_id` 真实存在 | 硬 |
| `quote_verbatim` | `quote` 能在该段逐字找到 | 硬 |
| `numbers_in_quote` | 数值必须出现在引文里 | 硬 |
| `comparability_tested` | 定量指标六维体检齐全 | 硬 |
| `verdicts_valid` | 结论在三种之内，非 comparable 必有合法归因 | 硬 |
| `contract_fields_present` | 工单合同字段都在结果根上 | 硬 |
| `units_recorded` | 数值单元格带单位 | 软 |

## 两个状态怎么读

- `status = ok`：十项全过
- `status = partial`：无硬伤但有软伤（例如数值缺单位）
- `status = blocked` + 退出码 2：出现硬伤 → **不要交付**，按 `failed_hard` 修

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_workorder`（rc2） | 确认 `/input/comparison-workorder.json` 存在；它决定字段与合同 |
| `reason=no_documents`（rc2） | 语料为空或全被跳过：检查 `/input/corpus/` |
| `quote_verbatim` 失败 | 引文必须从**该段**复制，跨段引用请拆成两个单元格 |
| `docs_covered` 失败 | 补上缺的那篇：有数据就加细胞，没数据就进 `unreported` |
| `comparability_tested` 失败 | 给该指标补一条 `comparisons`，`dims_checked` 写全六维 |
| 想"取平均" | 先看 `verdict` 是否 `comparable`；不是就不能平均，只能并列并归因 |

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
```

21 项断言真跑「预处理 → 填矩阵 → 核验」，含 7 组"故意做错"的矩阵（伪造引文 / 数值与引文不符 / 漏掉一篇论文 /
体检缺维度 / 归因乱写 / 完全不给比较 / 字段不在工单里）与 2 条降级路径。

## 预算与边界

- 预处理与核验是纯脚本，Agent 只填一次矩阵；3 个案例不需要 64 次请求。
- 不做 PDF 解析（若语料是 PDF，需要先用别的 Skill 转文本）、不做文献检索。
- 不判断"哪篇论文的方法更好"；只保证**对照关系与来源可复核**。
- 可比性维度按工单给的口径；工单未给时用默认六维（task / metric / units / material / pollutant / budget）。
