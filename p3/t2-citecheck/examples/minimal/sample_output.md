# 最小示例示意输出（示例，非正式案例结果）

> **示例，非正式案例结果。** 仅展示字段形态；真实输出以 `result.json` / `report.md` 为准。

- `case_id`: `minimal-cite-demo`
- `status`: `ok`
- 逐条清单（简表）：

| claim | 位置 | 原文（摘） | 判定 | 严重度 | 引用存在 | 引用支持 | 修改建议 |
|---|---|---|---|---|---|---|---|
| C1 | manuscript.md p1 | Treatment increased yield by 25%... | supported | none | true | true | 无需修改 |
| C2 | manuscript.md p2 | A lunar sample contained 7.5% helium... | not_verified | high | false | false | 删去或替换为资料库中可核验来源 |
| C3 | manuscript.md p3 | The catalyst reduced the activation energy... | partially_supported | medium | true | false | 将页码改为实际 p.2 |

- `categories`: 六类问题键 `fact_check / citation_support / method_design / statistical_reporting / argument_chain / academic_norms` 均在 `summary.category_counts` 中给出计数（示例里仅部分为 0 或 >0）。
- `itemized_checklist[]` 每条含 `location / original_text / verdict / severity / suggestion / category / categories / citation_exists / citation_supports / page / verbatim_quote`。
