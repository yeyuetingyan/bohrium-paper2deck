# 示例输出（示例，非正式案例结果）

> **示例，非正式案例结果**。以下为 `examples/minimal` 合成输入按四步流程实跑的字段摘录，不是平台固定案例结果。

- `case_id`: `minimal-trend-demo`
- `status`: `ok`
- `checks`: 16/16 pass（12 硬 + 4 软；含 `statistical_support`、`anti_pattern_guards`、`protocol_and_scope_present`、`representative_stage_coverage`）
- `result.products`: `trends=2`、`topic_evolution=2`、`representative_works=3`、`gaps=1`
- `evidence_matrix`（16 行：12 行产品/gap 证据 + 4 行 `record_screening`；`records` 表 5 条含 excluded R5）：
  - `T1`：`D001/p001`，`state=directly_supported`，`quote_verified=true`
  - `T2`：`D001/p001,p002,p004`，`state=reasonable_inference`，`quote_verified=true`
  - `E1`：`D001/p002,p003`，`state=directly_supported`
  - `E2`：`D001/p004`，`state=reasonable_inference`
  - `RP1`–`RP3`：分别对应 R1/R2/R3，`selection_basis` 为 `first passivation report + stage_cover`、`stability milestone + stage_cover`、`scaleup first report + stage_cover`
  - `G1`：`D001/p004`，含 `exclusion_evidence`（同一段逐字引文）与 `search_scope`
- `stats.yearly_counts`: `{"2020":1,"2021":1,"2022":1,"2023":1}`
- `stats.topic_counts`: `{"benchmark":1,"encapsulation":1,"fabrication":1,"passivation":1,"protocol":1,"scaleup":1,"stability":2}`
- `stats.growth`: `{"from_year":2020,"to_year":2023,"from_count":1,"to_count":1,"delta":0,"ratio":1.0}`
- `records`: R1–R4 included（`year_basis=online`，带 source 与纳排理由），R5 excluded（无来源，仅出现在 `records` 表并在报告中列明，不进入统计）
- `uncertainty`: 2 条（小样本不外推；器件面积口径不可直接比）
- 最终产物：`result.json`、`evidence_matrix.csv`、`evidence_matrix.json`、`trends.json`、`topic_evolution.json`、`representative_works.json`、`gaps.json`、`report.md`
