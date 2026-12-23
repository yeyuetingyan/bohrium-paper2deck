# 最小调用示例（example，非正式案例结果）

> **示例，非正式案例结果**：`materials/notes.md`、`records.json`、`analysis.json` 是为演示接口编写的合成材料，不是平台固定案例或正式答案。

## 输入

- `case.json`：`case_id` 与 `output_contract`
- `task.md`：任务说明
- `materials/notes.md`：4 段合成笔记（2020–2023）
- `records.json`：4 条纳入记录 + 1 条排除记录（`ts_prep.py` 会复制到 `work/records.json`）
- `analysis.json`：Agent 写法示意（4 类产物 + 三态 + 证据 + uncertainty；`ts_prep.py` 会复制到 `work/analysis.json`）

## 调用

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B scripts\ts_prep.py --input examples\minimal --work <tmp>\work
D:\Python\python.exe -B scripts\ts_compute.py --work <tmp>\work
D:\Python\python.exe -B scripts\ts_check.py --work <tmp>\work
D:\Python\python.exe -B scripts\ts_assemble.py --work <tmp>\work --out <tmp>\out
```

## 示意输出（节选）

- `status: ok`；`evidence_matrix` 16 行（12 行产品/gap 证据 + 4 行 `record_screening`，全部 `quote_verified=true`）；`checks_passed: 16/16`（12 硬 + 4 软全过）。
- `records` 表含 5 条记录（4 included + 1 excluded R5，含纳排理由/比较字段/source），`result.records_excluded=1`。
- `products` 条数：`trends=2`、`topic_evolution=2`、`representative_works=3`、`gaps=1`。
- `stats.yearly_counts`: `{"2020":1,"2021":1,"2022":1,"2023":1}`；`year_range`: `[2020,2023]`；`topic_counts.stability=2`。
- 三态示例：`T1/T2/E1/E2/RP1–RP3/G1` 均带 `state`（`directly_supported` / `reasonable_inference`），并可在 `report.md` 中看到中文标签。
- 完整实测见 `sample_output.md`；示意输出不是正式案例结果。
