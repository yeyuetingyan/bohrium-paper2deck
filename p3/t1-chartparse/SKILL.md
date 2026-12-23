---
name: chart-data-extraction
description: 从科研图表图片与原始表格中提取可复算的数值数据并保留证据链：识别轴类型/刻度/单位、series、点位、误差线与显著性，按像素标定反算数据，图不清或过小一律标 unreadable/not_verified，绝不猜数。
---

# chart-data-extraction

## 这个包解决什么

把“图里看起来是 25%”变成可复核的结构化数据。流程把**图像事实**（尺寸、哈希、可读性、颜色簇、轴线）、**读数**（轴刻度像素、series 点位像素、误差线）与**原表**分开记录，再由脚本按刻度标定反算数值；每个点都能回落到原图像素与来源页码。图像太小、空白、无轴或读数缺失时，如实标 `unreadable` / `not_verified`，不生成看似完整的数。

## Workflow

1. **盘点输入**：
   ```bash
   python scripts/chart_prep.py --input /input --work /app/work
   ```
   产出 `work/inventory.json`：输入文件 SHA-256、每张图的尺寸/可读性/问题（`too_small`、`blank_or_low_contrast`、`no_axis_or_data` 等）、颜色簇与疑似轴线，以及所有原表（CSV/TSV/JSON/Markdown 表）的列、行、来源行号与哈希。原表原样保留，不做单位换算。
2. **提供图的读数**：实际查看图像后，在 `work/reading.json`（也可由 `/input/reading.json` 提供）中填写你**真正看见**的内容：`image`、`chart_type`、`source {paper,page,figure,caption}`、x/y 轴 `label`、`unit`、`scale`（linear/log）、至少两个 `ticks: [{pixel,value}]`，每个 series 的 `name`、`color`、`points: [{pixel:[x,y], x?, y?, error_y?, error_x?, label?}]`。看不到坐标轴/刻度、图太小或模糊时填 `unreadable: true` 并留空 series；不要用领域知识补点。字段模板见 `references/reading-template.json` 与 `references/reading-guide.md`。
3. **标定并抽取**：
   ```bash
   python scripts/chart_extract.py --work /app/work
   ```
   脚本用 ticks 做最小二乘线性/对数标定，按每个点的像素反算 `x_calibrated`/`y_calibrated`；若同时填了 x/y，会检验是否落在容差内；检查像素越界、图像可读性、点位颜色与 series 颜色是否一致。没有 `reading.json` 时会写 `reading_template.json` 并输出 `partial` 的 `chart.json`，不会自动编造。
4. **独立复核**：
   ```bash
   python scripts/chart_check.py --work /app/work
   ```
   检查所有不可读图是否被点名、不可读图上是否被塞入伪造点、轴标定是否可从 ticks 重算、点位 x/y 是否与像素标定一致、每点是否有 pixel locator 与 value_source、原表行列是否保留；另校验 17 个逐字中文评分字段（`scoring_contract_fields`）与执行轨迹链（`trace_chain_complete`，每步映射产物与 locator；失败→恢复记录由自检断言并写入 `trace.recoveries`）。任一 hard failure 非零退出并点名对象。
5. **组装结果**：
   ```bash
   python scripts/chart_assemble.py --input /input --work /app/work --out /app/output
   ```
   写出 `/app/output/result.json` 与 `report.md`：图件可读性、轴与单位、series 点位表（x/y/误差/像素/是否 verified）、原表清单、`not_verified` 与限制。`result.json` 同时镜像 `case.json` 的 `output_contract` 字段。
6. **复核边界**：读 `report.md` 的“未验证项与边界”，确认 `unreadable` 图没有被下游当作数据；若 `status` 为 `blocked`/`partial`，在交付说明中明说缺少什么。

## Validation

1. `python tests/selftest.py` 必须打印 `33/33 checks passed` 且 `rc=0`；夹具现场生成一张 480×320 可读图 `true_chart.png`（含轴、6 个带误差线点位、1 张 CSV 原表）与 40×40 坏图 `bad_chart.png`、无法解码的 `corrupt_scan.png`。
2. 自检断言好图：6 个点全部按轴刻度反算成功（首点像素 [140,200] → x≈2.105263、y≈33.333333），`chart_check.py` 11 项检查全过，结果 `status=ok`，原表 3 行解析，报告含 `Figure 1`、轴标签 `Time` 与来源页码；`axis_type=linear`、`tick_start/tick_interval/unit_magnitude`、每点 `x_unit/y_unit/x_precision/y_precision/error_range/reading_state=directly_readable/reading_path` 与 `data.csv` 都存在；`unit_magnitude("min"/"ppm")` 按基本单位、`("µg/L"/"mV")` 按 SI 前缀解析。
3. 自检断言坏图：`bad_chart.png` 被 `inventory` 标 `too_small:40x40` 且 `readable=false`，`chart.json.unreadable.image == "bad_chart.png"`，`series` 为空，`result.json.status == "blocked"`，`report.md` 与 `not_verified` 都点名该文件；`corrupt_scan.png` 记 `decode_failed` 并出现在报告/`unreadable_images`，组装不崩溃。
4. 负向注入 A：把好图首点的 `x_claimed` 改成 20.0 → `chart_check.py` 非零并点名 `x_claim_out_of_tolerance` 与 `red`；B：只改上报 `x=999.0`（不改像素/标定）→ 非零并点名 `x_reported_value_out_of_tolerance`；C：在坏图上塞入 `verified=true` 假点 → 非零并点名 `unreadable_has_no_fabricated_points` 与 `bad_chart.png`。
5. 变异测试：把临时副本 `chart_prep.py` 的 `MIN_WIDTH/MIN_HEIGHT` 改为 1 后，40×40 坏图翻成 `readable=true`，证明“坏图必须不可读”的断言依赖真实阈值；无 `reading.json` 时全流程不崩溃，输出 `partial` 且 `axes=None`。
6. 自检检查包体：≤50 文件、单文件 ≤500 KB、总量 ≤2 MB、纯文本（无 png/pdf/pptx/docx/pyc）、无 `__pycache__`。
7. 任意真实输入先看 `work/checks.json`：`status` 必须为 `pass`；再看 `result.json.not_verified`，缺页/缺标题/缺刻度/缺单位的项不得被静默忽略。

## 适用条件

- 输入有科研图表图像（PNG 为主；其他格式在 Pillow 可用时解码，否则记 `decode_failed`）和/或原表 CSV/TSV/Markdown 表。
- 需要 Agent 具备看图能力，按真实像素填写 `work/reading.json`（轴 ticks、series 点位、误差与颜色、来源页码/图注）；脚本不做 OCR 或视觉语义理解。
- 需要单位/精度/误差范围/三态（图中直接可读 / 合理推断 / 无法确定）与像素级可复核路径的结构化输出。
- 不适用：自动 OCR 扫描图、自动曲线拟合、多面板逐面板分割、对读错刻度但要求脚本自动纠正的任务。

## 异常处理

- 先查 `warnings` 与 `not_verified`：缺 reading、图不可读/过小/损坏、坐标轴刻度不足、单位/标签/页码/图注缺失都显式记录，状态降级为 `partial`/`blocked`，不猜数。
- `chart_prep.py` 缺输入或写文件失败：返回非零，停止后续步骤；不要用空 inventory 生成假图。
- `chart_extract.py` 遇到非法 JSON/非对象 reading：写 `reading_template.json` 与 `partial` 的 `chart.json`（`axes=None`），Agent 修好 reading 后重跑。
- `chart_check.py` 任一 hard failure：非零退出并在 stdout 打 `FAIL <check> :: <detail>`；按对象修数据/标注重跑，不改小检查或跳过。
- `chart_assemble.py` 发现 `checks.json` 缺失或 hard failure：状态降级并加 warning；检查输出是否被截断/路径不可写，修复后重跑。
- 运行 `RUNBOOK.md` 的失败处理表与 `scripts/gain_compare.py` 可复跑对照；不得把 `not_verified` 项改写为确定结论。

## Failure modes

| 症状 | 动作 |
|---|---|
| `inventory` 里 `readable=false`（`too_small`/`blank_or_low_contrast`/`no_axis_or_data`/`decode_failed`） | 在 `reading.json` 写 `unreadable:true`、不填 series；`chart_assemble` 会把该图命名为 `not_verified`；不要根据文件名或上下文补数据。 |
| `reading.json` 没有 x/y 轴或少于 2 个 ticks | 该轴 `calibration.ok=false`，点位只能标 `reported_only` / `not_verified`；补真实刻度，不要用默认 0–100 猜标定。 |
| `x_claim_out_of_tolerance` / `y_claim_out_of_tolerance` | 填写的 x/y 与像素刻度反算不一致：重看像素或刻度；不要同时保留互相矛盾的声明值。 |
| `pixel_out_of_bounds` / `pixel_missing` | 点位像素不在图内或未填；从 reading 删除该点或修正像素坐标，再重跑。 |
| `pixel_color_mismatch` | 该像素颜色与 series 标称颜色差太多；确认是否点错位置/系列，或视觉读数时颜色受抗锯齿影响，人工复核。 |
| `unreadable_has_no_fabricated_points` | 不可读图上出现了点；立即删除，检查是否把模板/猜测值写进了 `series`。 |
| `log_scale_requires_positive_ticks` / `duplicate_tick_pixels` | 对数轴刻度必须 >0 且像素不重复；修正 ticks 或把 scale 改为实际类型。 |
| 多张图/多面板 | 当前 `reading.json` 选一张主图；其他图在 `other_images` 里保留事实，不可读的会被点名；不要只挑好看的一张而隐藏坏图。 |
| `chart_prep` 未发现原表 | 在 `warnings` 与 `not_verified` 说明；不要用 OCR 或编造表格补“原表”。 |
| `chart_check` 非零 | 按 `FAIL <check> :: <detail>` 点名修复；不得改小校验脚本或跳过 `checks.json`。 |
