# examples/minimal · T1 最小调用示例

> **示例，非正式案例结果。** 本目录只提供一组最小输入与调用方式；示例输出（`sample_output.md`）不是平台正式案例结果，也不代表评测分数。

## 输入

- `case.json` / `task.md`：任务与输出合同字段。
- `reading.json`：示例读数（两处像素点、轴刻度 0..10 s 与 0..100 mV、误差值）。
- `table1.csv`：一小组原表。
- `make_minimal_png.py`：运行时在临时目录生成 `minimal_chart.png`（不把二进制放进包）。

## 调用（在包根目录，临时目录自定）

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
python -B examples/minimal/make_minimal_png.py --out "$env:TEMP\minimal-chart\minimal_chart.png"
$in="$env:TEMP\minimal-chart\input"; $work="$env:TEMP\minimal-chart\work"; $out="$env:TEMP\minimal-chart\out"
New-Item -ItemType Directory -Force $in,$work,$out | Out-Null
Copy-Item examples/minimal/case.json,examples/minimal/task.md,examples/minimal/reading.json,examples/minimal/table1.csv $in
Copy-Item "$env:TEMP\minimal-chart\minimal_chart.png" $in
Copy-Item $in\reading.json $work
python -B scripts/chart_prep.py --input $in --work $work
python -B scripts/chart_extract.py --work $work
python -B scripts/chart_check.py --work $work
python -B scripts/chart_assemble.py --input $in --work $work --out $out
```

## 示意输出

见 `sample_output.md`（示例，非正式案例结果）：两点约 `(2.105263 s, 33.333333 mV)` 与 `(6.315789 s, 66.666667 mV)`，`reading_state` 为 `directly_readable`，`data.csv` / `result.json` 含单位、精度、误差范围与读取路径。
