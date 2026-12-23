---
name: citation-fact-audit
description: 对论文或科研材料做引用与事实核验——逐条给出原文位置（章节+段号+逐字片段）、问题类别（引用支持/事实来源/方法设计/统计/论证链/学术规范）、严重度、依据与可执行建议；引用类结论必须能解析到参考文献表，判断不了的标 no_judgement 进待复核，并输出引用解析体检（引而未列、列而未引）。当任务要求"引用核验""事实核验""论文审查""证据定位""审查单"时使用。
---

# citation-fact-audit

## 四条硬规矩（先读）

1. **每条发现必须指到原文**：`location{section, para_id}` + 逐字 `quote`，脚本回该段逐字核验。
2. **引用类结论必须能解析**：`citation_record` 要么 `resolved` 到文献表里的编号 + 支持级别（`fully_supported / partially_supported / not_supported`），要么 `unresolved` + 原因。
3. **建议必须可执行**：含动作动词（补充 / 改写 / 降级 / 删除 / 标注 / 核对…）；写「建议加强论证」直接判失败。
4. **不许冒称**：不写"已联网核实全部引用""已完成全文审查"；判断不了就 `no_judgement` + 理由，进待复核。

## 何时触发

- 投稿前自查引用是否支持结论、事实来源是否可靠
- 审稿时要把"问题出在哪句"写清楚给作者
- 需要一份别人能抽样复核的审查单

## 适用条件

- 输入是一篇**有参考文献表**（内嵌在稿件末尾，或独立的 `references.md`）的稿件或材料，格式为 Markdown/纯文本
- 任务是"逐条核验引用与事实、给出可复核的审查单"，而不是润色、查重或重算数据
- 需要联网核实文献真实性的场景**不适用**（本 Skill 不联网，见"预算与边界"）

## 输入

- `/input/case.json`（含 `output_contract`）与 `task.md`
- `materials/manuscript.md`（稿件；参考文献表可内嵌在末尾）
- `materials/references.md`（可选，独立文献表）
- 附加材料（可选）：原始数据、伦理批件、补充材料

## 流程（三步，第一与第三步确定性）

### 第 1 步：`scripts/audit_prep.py`

```bash
python scripts/audit_prep.py --input /input --out /app/work
```

产出 `work/plan.json`：稿件结构（节 / 段 / 句数）、**带引用的候选主张** `CL001…`、引用-文献表解析结果（含 `cited_but_missing_in_bib` / `in_bib_but_never_cited`）、类别提示、受控词表；`work/manuscript.json` 供逐字核验。

### 第 2 步：Agent 写 `work/audit.json`

```json
{
  "findings": [{
    "category": "citation_support", "severity": "major",
    "location": {"section": "摘要", "para_id": "p001"},
    "quote": "本研究证明界面钝化可将效率提升 30%[1]",
    "claim_id": "CL001",
    "citation_record": {"kind": "resolved", "ref_number": "1", "support_level": "partially_supported"},
    "detail": "引文未支持 30% 的相对提升，且不构成因果证明",
    "suggestion": "把「证明」改为「提示」，并将 30% 改为引文报告的实际数值",
    "evidence": "[1] 摘要只给出钝化与效率的关联"
  }],
  "unresolved": [{"claim_id": "CL010", "reason": "文献表缺 [6]，无法判断其是否支持该结论"}],
  "coverage": {"checked_sections": ["摘要", "方法", "结果", "讨论", "参考文献"]},
  "notes": "本报告只对给定稿件核验，未联网核实文献真实性。"
}
```

受控词表：

| 字段 | 取值 |
|---|---|
| `category` | `citation_support` / `fact_source` / `method_design` / `statistics` / `argument_chain` / `norms` / `other` |
| `severity` | `major` / `minor` / `info` |
| `support_level` | `fully_supported` / `partially_supported` / `not_supported` / `no_judgement` |

### 第 3 步：`scripts/audit_assemble.py`

```bash
python scripts/audit_assemble.py --work /app/work --out /app/output
```

产出 `result.json`（合同字段在根上）、`findings.md`、`findings.csv`、`citation-audit.json`、`report.md`、`verification.json`。

## Validation（十一项 = 9 硬 + 2 软，脚本执行并逐条落盘）

> 注：`contract_fields_present` 当前实现对给定 `output_contract` 恒为通过（覆盖缺口，见 `bohrium\status\BLIND-T2-merge-2026-12-23.md`）。

| 检查 | 判据 | 硬/软 |
|---|---|---|
| `audit_present` | 有发现 | 硬 |
| `findings_located` | `location` 指向真实存在的段 | 硬 |
| `quotes_verbatim` | `quote` 在该段逐字命中 | 硬 |
| `categories_valid` / `severities_valid` | 取值在受控词表内 | 硬 |
| `citations_valid` | 引用类发现必须有记录；`resolved` 编号须在文献表内；`unresolved` 须给原因 | 硬 |
| `suggestions_executable` | 建议含动作动词、非空泛套话 | 硬 |
| `no_forbidden_claims` | 不冒称（**否定语境跳过**） | 硬 |
| `contract_fields_present` | 合同字段齐全（当前实现恒通过 —— 见上注） | 硬 |
| `severity_category_coherent` | 规范类问题不该判 `major` | 软 |
| `sections_covered` | 声明的已查章节覆盖稿件章节 | 软 |

## 两个状态怎么读

- `status = ok`：十一项全过
- `status = partial`：无硬伤但有软伤（严重度失真 / 章节未覆盖）
- `status = blocked` + 退出码 2：出现硬伤 → 不要交

## Failure modes

| 症状 | 动作 |
|---|---|
| `reason=no_manuscript`（rc2） | 缺 `materials/manuscript.md` |
| `findings_located` 失败 | `para_id` 必须来自 `plan.json` 里真实存在的段 |
| `quotes_verbatim` 失败 | 引文从稿件该段复制；跨段引用拆成两条发现 |
| `citations_valid` 失败 | 引用类发现要么写 `resolved` + 文献表编号，要么写 `unresolved` + 原因 |
| `suggestions_executable` 失败 | 改成"改哪一句 / 补什么证据 / 把哪个结论降级" |
| `severity_category_coherent` 软伤 | 参考文献缺 DOI 这类是 `info`/`minor`，不是重大科学缺陷 |

## 异常处理

- **材料缺失 / 空稿件**：`audit_prep.py` 直接 `rc=2` + `reason=no_manuscript`，不产出审查单
- **文献表缺号 / 引而未列**：写 `unresolved` + 原因（或写进 `citation_parse` 体检的 `cited_but_missing_in_bib`），**不猜**
- **看不清 / 判不了**：`support_level = no_judgement`，进 `unresolved` 待复核
- **Agent 产出的 `audit.json` 有硬伤**：`audit_assemble.py` 返回 `status=blocked`、退出码 2 → 不要交，按 `verification.json` 点名的那条去改
- **脚本执行环境**：只用 Python 标准库（无第三方依赖）；在任意 cwd 下用 `--input/--work/--out` 显式传路径，不依赖作者个人目录

## 自检

```bash
python tests/selftest.py --json tests/selftest-report.json
python demos/fail_demo.py
```

24 项断言真跑「拆稿 → 出审查单 → 核验」，含 10 组"故意做错"的审查单（定位不存在 / 引文对不上 / 类别越界 / 严重度越界 / 缺引用记录 / 编号不在文献表 / 空泛建议 / 冒称联网核实 / 诚实否认不误报 / 严重度失真）与 2 条降级路径。

## 预算与边界

- 预处理与核验是纯脚本，Agent 只出一遍审查单；3 个案例不需要 64 次请求。
- **不联网**：文献真实性、出版状态与撤稿信息需要人工或外部工具核验（写进 `uncertainties`）。
- 支持级别是逐条阅读判断，脚本只核验其**结构**（编号存在、级别合法），不判断判断本身对错。
- 不做文字润色、查重、原始数据重分析。
