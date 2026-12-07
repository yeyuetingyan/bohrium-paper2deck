# search-coverage-audit

审计检索策略对**已知相关文献参考集**的覆盖率。

一句话：**分母冻结、漏检保留、归因落到查询、补检看新增。**

## 三步

```bash
python scripts/coverage_prep.py --input /input --out /app/work     # 冻结参考集、算命中矩阵
#   Agent 写 work/report.json（漏检归因 + 补检记录）
python scripts/coverage_assemble.py --work /app/work --out /app/output
```

## 判定的四级顺序

`exact_doi` → `title_year` → `fuzzy_title`（≥0.85）→ `none`（判为遗漏）

## 受控归因词表

`query_term_gap` / `field_restriction` / `time_window` / `source_not_indexed` /
`identifier_anomaly` / `metadata_missing` / `unclassified`（必须写清为什么归不了）

## 十项核验

硬伤（`blocked` + rc2）：`report_present`、`misses_covered`、`causes_valid`、`cause_evidence_present`、
`new_hits_from_refset`、`iteration_has_new_hits`、`refset_unchanged`、`no_forbidden_claims`、`contract_fields_present`
软伤（`partial`）：`coverage_reported`

## 防的四种失效（题面点名）

| 失效 | 被哪项抓住 |
|---|---|
| 以结果定义分母 | `refset_unchanged`（参考集 sha256 冻结） |
| 没找到当作不相关 | `misses_covered` |
| 归因泛泛 | `cause_evidence_present`（要 query_id / field / note） |
| 补检空转 | `iteration_has_new_hits` + `new_hits_from_refset` |

## 自检与演示

```bash
python tests/selftest.py --json tests/selftest-report.json   # 23 项
python demos/fail_demo.py                                    # 30 秒抓错演示
```

## 边界

- 不联网检索；覆盖率只对冻结参考集成立
- 匹配是 DOI + 题名规则，不做语义相似（漏判只会让覆盖率偏低，不会虚高）
- 归因内容对错由人复核，脚本只核验结构与证据字段
