# 最小示例示意输出（示例，非正式案例结果）

> **示例，非正式案例结果。** 以下字段仅展示输出形态；真实运行以 `result.json` / `data.csv` 为准。

- `case_id`: `minimal-chart-demo`
- `status`: `ok`
- `axis_type`: `linear`；x 轴 `unit=s`, `tick_start=0.0`, `tick_interval=10.0`, `unit_magnitude={printed:"s", exponent:0}`；y 轴 `unit=mV`, `unit_magnitude={printed:"mV", prefix:"m", exponent:-3}`。
- `structured_data`（2 行示例）：

| point | x | x_unit | y | y_unit | y_error_range | reading_state | reading_path |
|---|---|---|---|---|---|---|---|
| signal.P1 | 2.105263 | s | 33.333333 | mV | [30.333333, 36.333333] | directly_readable | minimal_chart.png#pixel(140,200) -> x/y ticks |
| signal.P2 | 6.315789 | s | 66.666667 | mV | [64.166667, 69.166667] | directly_readable | minimal_chart.png#pixel(300,120) -> x/y ticks |

- `reading_states`: `{"directly_readable": 2, "reasonable_inference": 0, "cannot_determine": 0}`
- 说明：`data.csv` 输出同样的表头和数据；y 误差范围由 `y ± error_y` 计算；本文件是示意输出，不是正式案例结果。
