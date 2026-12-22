# 最小示例示意输出（示例，非正式案例结果）

> **示例，非正式案例结果。** 仅展示字段形态；真实输出以 `result.json` / `manuscript.md` / `report.md` 为准。

- `case_id`: `minimal-paper-demo`
- `status`: `partial`
- 章节层级与编号保留：`## Results`、`### Limitations`、`**Figure 1.** ...`、`**Table 1.** ...`；`citation_format` 保留 `[S1, p. 2]`。
- 论断状态：C1 `supported`；C2 `unsupported/red`（`number_not_in_materials: 90%`）；C3/C4 `not_verified`（`missing_page`）。
- `fact_consistency` 示例行：

| claim | 类型 | 值/单位 | 状态 | 来源落点 |
|---|---|---|---|---|
| C1 | statistical | 25 % | verified | M1 p2 |
| C1 | sample_size | n = 40 | verified | M1 p2 |
| C1 | statistical | p = 0.01 | verified | M1 p2 |
| C1 | doi | 10.0000/demo.s1 | verified | citation S1 metadata (input only) |
| C2 | statistical | 90% | not_supported | 无来源落点 |

- `material_index.materials` 示例：M1 `supports=[C1]`、`missing=false`；M2 `supports=[C3,C4]`、`missing=true`、`missing_reason=missing_page`；每行都含 `redundancy` 与 `conflict` 显式字段（可为空）。
