# references/export.md — 导出件规范与检查口径

导出件不是"截个图"。判分看的是：目标格式、尺寸、分辨率、字体、色彩检查；
**且这些必须由脚本实测**，不靠自述。

## 默认参数

| 项 | 默认 | 说明 |
|---|---|---|
| dpi | 300 | 印刷线稿常用 300；期刊要求 600 时用 `--dpi 600` |
| 画布宽 | 180 mm | 单栏约 90 mm、双栏约 180 mm；`--width-mm` 可覆盖 |
| 色彩空间 | DeviceRGB | 线稿与多色图用 RGB；灰度图组可用 DeviceGray |
| 字体 | Helvetica/Arial 家族的通用 sans | PDF 保留可提取文字层，**绝不把文字转成路径** |

## 实测项（写进 export_check.json）

```
png.width_px / png.height_px / png.dpi_effective / png.colorspace / png.alpha
pdf.page_pt / pdf.text_chars / pdf.fonts[]
svg.bytes / svg.sha256
```

- `dpi_effective` 由"像素宽 ÷ 页面物理宽"反算，用来验证 `--dpi` 真的生效；
  核验器 `V11` 允许 3 dpi 或 3% 的偏差。
- `pdf.text_chars > 0` 说明文字是可提取的；`V12` 是**硬伤**：截图式 PDF 无法通过。
- 字体缺失时不要假装成功：导出异常会原样写进 `export_check.json` 的 `error` 字段。

## 源文件可编辑性（V10 / V15）

`figure.svg` 必须满足：

1. 按图层分组：`layer-panels` / `layer-edges` / `layer-entities` / `layer-legend` / `layer-annotations`；
2. 文字是 `<text>` 节点而不是 `<path>` 轮廓；
3. 每个图面元素带 `data-claim` 与 `data-source`，便于独立复核与再编辑。

## 与核验的对应

| 检查 | 触发的核验项 |
|---|---|
| 分辨率是否达标 | `V11_png_export_conforms` |
| PDF 文字层 | `V12_pdf_text_extractable`（硬伤） |
| 图层与可选文字 | `V10_editable_text_preserved` / `V15_layered_source`（硬伤） |
| 越界/重叠 | `V13b_elements_within_canvas`（硬伤）/ `V13_no_element_overlap`（软伤） |
