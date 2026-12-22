# Chart reading guide

`reading.json` 只记录实际看见的东西；脚本负责把像素标定回数据值。

## 必填

- `image`：`/input` 下的相对路径（如 `figures/fig1.png`）。
- `axes.x`、`axes.y`：`scale` 为 `linear` 或 `log`；`ticks` 至少两个，每个 `{pixel, value}` 必须来自图上真实刻度。`pixel` 用图像左上角为原点的整数坐标（x 向右、y 向下）；`value` 是刻度对应的数值。
- `series[].name`、`series[].color`（可解析的 `#rrggbb` 或 `rgb(r,g,b)`）、`series[].points[].pixel`。`name` 无图例时可以写 `visible_series_1` 并在 `notes` 说明。
- `source.paper`/`page`/`figure`/`caption`：从论文或图注读取；没有页码就留空，结果会写 `source_page_not_reported`，不要补造。

## 可选但重要

- `points[].error_y` / `error_x`：误差线长度（数据单位）。如果图上有误差线但无法读清，保持 `null` 并在 `notes` 写明，不要填 0。
- `points[].label`：数据点标签、显著性字母/星号。
- `points[].x` / `y`：若视觉上能直接读数值可填；脚本仍会用像素反算并检查一致性。若只填像素，`x`/`y` 完全由标定得到。
- 显著性标记/拟合线：写进 `notes`；无法逐点量化的，不要伪装成点位。

## 不可读

图太小（<160×120 自动 `too_small`）、空白、无轴/无数据痕迹或无法解码时，`unreadable` 填 `true`，`series` 留空。`chart_prep.py` 仍会把原图 sha256、尺寸和 issues 写进结果。

## 点位颜色校验

若环境带 Pillow 或图是 8-bit PNG，脚本会在 `(pixel)` 的 3×3 邻域取平均色，与 `series.color` 比较（RGB 最大通道差 ≤55 视为匹配）。抗锯齿/半透明点导致 `pixel_color_match=false` 时，人工确认位置是否正确并在报告说明。
