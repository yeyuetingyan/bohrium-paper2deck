# chart-data-extraction

把科研图图片与原始表格转成可复算数据，并保留完整证据链：轴类型/刻度/单位、series、点位、误差线、显著性、原表行与来源页码；读不清就明确标 `unreadable` / `not_verified`。

## 做什么 / 不做什么

- **做**：图像盘点与可读性检测（尺寸、空白、轴线、颜色簇）、按轴刻度像素标定反算数据、逐点像素/误差/颜色校验、CSV/TSV/JSON/Markdown 原表解析、结果组装与独立一致性复核。
- **不做**：自动 OCR 或自动读图（读数由 Agent 实际查看图像后写入 `reading.json`）；不拟合曲线、不跑统计检验、不补图注或来源页码；不联网。
- **硬边界**：不可读图必须点名且不产出点位；无刻度不能用默认坐标猜值；缺失图注/页码/刻度会在 `not_verified` 列出，不编造。

## 怎么跑

```bash
# 1) 盘点输入图与原表（默认 /input -> /app/work）
python scripts/chart_prep.py --input /input --work /app/work

# 2) 查看图像后写 /app/work/reading.json（模板见 references/reading-template.json）

# 3) 标定/抽取
python scripts/chart_extract.py --work /app/work

# 4) 独立复核（失败非零并点名）
python scripts/chart_check.py --work /app/work

# 5) 组装 result.json 与 report.md
python scripts/chart_assemble.py --input /input --work /app/work --out /app/output
```

在没有 `reading.json` 时，`chart_extract.py` 会写 `work/reading_template.json` 并输出 `partial` 的 `chart.json`（不会猜数据），方便确认图像事实后再补读数。若输入带 `reading.json`，`chart_extract.py` 也会读取（优先 `--reading` 与 `work/reading.json`）。

## 输入

- `/input`：`case.json`（可选，支持 `output_contract`）、`task.md`（可选）、图像（PNG/JPEG/WebP/BMP/TIFF；PNG 8-bit 有纯标准库解码兜底，其余需 Pillow）、原表（CSV/TSV/JSON/Markdown 表）、可选 `reading.json` 与论文说明文件（供 `source.paper/page/figure/caption` 引用）。

## 输出

- `result.json`：`case_id`、`status`、`summary`、`figures`（图件事实、轴与单位、series 点位）、`tables`（原表列/行/哈希）、`evidence`、`not_verified`、`uncertainty`、`checks`、`sources`、`change_records`、`contract`。
- `report.md`：可读性盘点、轴/刻度/单位、series 点位表（x/y/误差/像素/verified）、原表清单、未验证项与限制。
- `work/checks.json`：11 项独立检查（不可读图点名、假点检测、图像哈希、标定重算、点位容差、像素 locator、原表行列、评分契约、轨迹链等）。
- 每个点：`pixel`、`x`、`y`、`x_calibrated`/`y_calibrated`、`calibration_consistent`、`pixel_color_match`、`verified`、`value_source`、`locator`。

## 阈值与判定

- `MIN_WIDTH=160`、`MIN_HEIGHT=120`；更小图 `too_small`，`readable=false`。
- `non_background_ratio < 0.003` 或深色+彩色像素 <20 → `blank_or_low_contrast`；既无长轴线也无颜色簇 → `no_axis_or_data`。
- 轴标定：ticks 像素/数值做最小二乘线性拟合；`scale=log` 时对 `log10(value)` 拟合，要求所有 tick value >0。
- 点位容差：`max(2% 轴跨度, 2% 标定值, 1e-6)`；超差记 `*_calibration_mismatch` 且 `verified=false`。
- 颜色匹配：`(pixel)` 3×3 邻域平均色与 series 色 RGB 最大通道差 ≤55。

## 边界

- 自动读图/曲线拟合不在本包内；`reading.json` 的读数是 Agent 视觉判断，脚本只能检验坐标自洽与颜色/像素边界，不能证明读对了语义。
- 对数轴、反向轴（例如 y 轴向下数值增大）需在 ticks 中按真实值填写（反向轴由拟合斜率为负自然处理）；未在 ticks 体现的断轴/双轴不会自动识别，需在 `notes` 说明。
- 表格只解析标准 CSV/TSV/JSON/Markdown 表；Excel `.xlsx` 未内置解析，遇到时会在 `warnings` 记录，请先转 CSV 或手工提供原表。
- 多面板/多图时当前 `reading.json` 选一张主图，其余图保留事实并可被点名；不要只报告可读的那张。

## 返修版新增（2026-12-22）

- 官方字段对齐：`result.json`/`data.csv` 输出单位、精度、误差范围、像素读取路径、三态 `reading_state`（图中直接可读/合理推断/无法确定）、`axis_type`（linear/log/dual）、`tick_start/tick_interval`、`unit_magnitude`。
- `RUNBOOK.md`：完整调用/输入输出/关键方法/适用条件/限制/失败处理/自查/脚本资源表。
- `EVIDENCE-GAIN.md` + `evidence-gain/`：同输入 base vs Skill 可复跑对照与原始输出；`scripts/gain_compare.py`。
- `examples/minimal/`：最小调用示例（**示例，非正式案例结果**）。
