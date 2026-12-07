# citation-fact-audit

对论文做**引用与事实核验**：每条发现都要指到原文那一句，并给出类别、严重度、依据与可执行建议。

一句话：**定位到句、引用可解析、建议能执行、判断不了就标待复核。**

## 三步

```bash
python scripts/audit_prep.py --input /input --out /app/work     # 切稿、抽引用、解析文献表
#   Agent 写 work/audit.json（findings / unresolved / coverage）
python scripts/audit_assemble.py --work /app/work --out /app/output
```

## 产物

| 文件 | 内容 |
|---|---|
| `findings.md` | 逐条发现（位置 / 原文 / 依据 / 建议 / 引用记录）+ 待复核清单 |
| `findings.csv` | 可入表统计的审查单 |
| `citation-audit.json` | 引用解析体检：引而未列、列而未引、逐条支持级别 |
| `result.json` / `verification.json` | 结果（含合同字段）+ 十二项核验明细 |

## 受控词表

- 类别：`citation_support` / `fact_source` / `method_design` / `statistics` / `argument_chain` / `norms` / `other`
- 严重度：`major` / `minor` / `info`
- 支持级别：`fully_supported` / `partially_supported` / `not_supported` / `no_judgement`

## 十二项核验

硬伤（`blocked` + rc2）：`audit_present`、`findings_located`、`quotes_verbatim`、`categories_valid`、
`severities_valid`、`citations_valid`、`suggestions_executable`、`no_forbidden_claims`、`contract_fields_present`
软伤（`partial`）：`severity_category_coherent`、`sections_covered`

## 自检与演示

```bash
python tests/selftest.py --json tests/selftest-report.json   # 24 项
python demos/fail_demo.py                                    # 30 秒抓错演示
```

## 边界

- 不联网核验文献真实性与撤稿信息
- 支持级别由 Agent 判断，脚本只核验结构合法性
- 不做润色、查重、原始数据重分析
