# RUNBOOK · chart-data-extraction（T1）

- 适用任务：`challenge-f35e4ca5` 科研图表解析
- 包目录：`bohrium\p3\t1-chartparse\`
- 版本：2026-12-23 W4 版（自检 33/33；包体检查通过；新增评分契约、执行轨迹与失败恢复）
- 目标：把图中读数变成**带单位、精度、误差范围的结构化数据**，并保留**可复核读取路径**与**三态标注**（图中直接可读 / 合理推断 / 无法确定）。

## 1. 适用条件

- 输入至少有一张图表图像（PNG 为主；其他格式：Pillow 可用时解码，否则记 `decode_failed` 并标不可读）和/或原表 CSV/TSV/Markdown 表。
- 使用 Agent 具备图像查看能力，能按真实像素填写 `reading.json`；本包脚本**不做 OCR/视觉语义识别**，只做标定、像素/颜色/轴校验与组装。
- 可接受离线运行（无网络），仅用 Python 标准库；Pillow（`PIL`）与 PyMuPDF 为可选增强。
- 不适用：需要自动 OCR 扫描图、需要拟合曲线/显著性检验、需要多面板逐面板自动分割的任务；多面板时当前只选一张主图，其他图保留事实并可被点名。

## 2. 完整调用步骤

所有命令在包根目录（或把脚本路径写绝对）；平台容器内默认 `/input`、`/app/work`、`/app/output`。

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# 1) 盘点：输入文件、图像可读性/尺寸/哈希、表格
python -B scripts\chart_prep.py --input /input --work /app/work
# 2) Agent 阅读图像后写 work/reading.json（可在 /input/reading.json；模板见 references/reading-template.json）
#    至少：image、axes.x/y 的 unit/scale/ticks[{pixel,value}]、series[].points[{pixel,error_y?,error_x?}]、source{paper,page,figure,caption}
# 3) 标定与抽取
python -B scripts\chart_extract.py --work /app/work
# 4) 独立一致性检查（非零退出必须修复，不得跳过）
python -B scripts\chart_check.py --work /app/work
# 5) 组装
python -B scripts\chart_assemble.py --input /input --work /app/work --out /app/output
```

- 无 `reading.json` 时 `chart_extract.py` 会写 `work/reading_template.json` 与 `partial` 的 `chart.json`，退出 0 但不伪造数据。
- 运行 `examples/minimal/` 的示例流程见该目录 `README.md`（**示例，非正式案例结果**）。

## 3. 输入输出解释

### 输入

| 文件 | 说明 |
|---|---|
| `case.json` | 任务信息、`output_contract`（输出合同字段会被镜像到 `result.json`） |
| 图像 | 主图由 `reading.json.image` 指定；其余保留在 `other_images`。尺寸过小（`<160×120`）、空白/低对比、无轴/无数据、解码失败都判 `readable=false` |
| `reading.json` | Agent 真实读数：轴 ticks 像素/数值、scale（`linear`/`log`，可选 `axes.y2` 双轴）、series 点像素/误差/颜色、`source` 页码与图注；可选 `axes.*.precision`、`decimal_places`、`axis_type` |
| 原表 | CSV/TSV/Markdown 表：原样解析列、行、定位与哈希，不做单位换算 |

### 输出（`/app/output/`）

| 文件 | 内容 |
|---|---|
| `result.json` | 契约字段 + `axes`/`axis_type`/`axis_types`/`calibration_record`/`structured_data`/`reading_states`/`figures`/`evidence`/`not_verified`/`checks` |
| `data.csv` | 结构化数据表：series/point_id/x/x_unit/y/y_unit/error_x/error_y/x_error_range/y_error_range/x_precision/y_precision/reading_state/reading_state_label/reading_path/pixel_x/pixel_y/verified/source_page/caption |
| `report.md` | 人类可读复核报告：图件可读性、坐标轴类型/刻度起点与间隔/单位量级/精度、点位与误差表、三态计数、原表清单、未验证项 |

每个点与轴的关键字段：

- `axis_type` / `axis_types`：`linear` / `log` / `dual`（含 `y2` 时）；`tick_start`、`tick_interval`（线性为差值，对数为比值 `interval_type=ratio`）、`unit_magnitude`（打印单位 + SI 前缀指数 + 基单位）、`precision`/`resolution`（数据单位/像素；若 reading 给出 `precision` 则用 reading 值并标来源）。
- 点：`x`/`y`、`x_unit`/`y_unit`、`x_precision`/`y_precision`、`error_x`/`error_y`、`x_error_range`/`y_error_range`、`reading_state`（`directly_readable` / `reasonable_inference` / `cannot_determine`）、`reading_path`、`locator`（图像 + 像素 + 方法）。
- 三态判定：像素在界内、双轴标定成功、无矛盾、像素颜色与标定值支持且 `verified=true` → `directly_readable`；标定成功但颜色不可验证（如未提供颜色/图像解码缺失）→ `reasonable_inference`；不可读/越界/标定不全/矛盾/颜色不符 → `cannot_determine`（进 `not_verified`，不产出可用点）。

## 4. 关键方法

1. 轴刻度最小二乘线性或 log10 标定；`chart_check.py` 从 ticks 独立重算 slope/intercept 并核对结果。
2. 上报/声明 x/y 与像素标定值按轴跨度 2% 容差核对；只改上报值也会被抓（`x_reported_value_out_of_tolerance`）。
3. 不可读图不生成任何点；坏图/损坏图显式进 `not_verified` 与报告。`chart_check.py` 会独立核对不可读边界、图像哈希、单位/精度/误差范围/三态字段。
4. `chart_assemble.py` 不重写数据；若 `checks.json` 有 hard failure 或缺 `checks.json`，状态降级并写 warning。
5. 未提供单位/标签/页码/图注/原表时分别写入 `not_verified`，不猜。

## 5. 适用场景与限制

- 适用：论文/报告中的折线、柱状、散点、误差线、半对数轴读数回验；原表对照；需要向审稿人展示像素级换算过程。
- 限制：脚本不自动识别图像语义，`reading.json` 的视觉读数正确性是 Agent/人工责任；曲线重叠/遮挡/端帽可能无法靠点位还原；非 PNG 或 Pillow 缺失时只能记 `decode_failed`；多面板只处理主图；精度来自刻度分辨率或 reading 声明，不代表仪器精度。

## 6. 失败处理

| 症状 / 退出 | 处理 |
|---|---|
| `chart_prep` 缺输入/无可读图 | 确认 `/input` 文件；若确无图，保留 `blocked` 与 `not_verified`，不要伪造 |
| `reading.json` 缺失/非法 JSON | 运行会写模板并输出 `partial`；补真实读数后重跑，不能猜数 |
| `image_not_in_inventory` | `reading.image` 不在输入库存；改为实际图像文件名或把图放入 `/input` |
| `axis:*:insufficient_ticks` / `log_scale_requires_positive_ticks` | 补至少 2 个真实刻度；log 轴刻度必须 >0 |
| `pixel_out_of_bounds` / `pixel_missing` | 修正像素坐标或移除该点 |
| `pixel_color_mismatch` / `x_calibration_mismatch` | 重看原图点位/颜色/刻度；不要同时保留冲突值 |
| `chart_check` 非零 | 读 `FAIL <check> :: <detail>` 点名修复后重跑；不得改小检查脚本 |
| `checks_missing_run_chart_check` | 组装前漏跑 `chart_check.py`；状态已降级 `partial`，重跑第 4 步 |

## 7. 自查方法

```powershell
D:\Python\python.exe -B tests\selftest.py          # 必须 33/33 checks passed, rc=0
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain   # 复跑增益对照
```

任意真实输入检查：`work/checks.json.status == "pass"` 且 `hard_failures == []`；`result.json` 的 `summary.n_directly_readable/n_reasonable_inference/n_cannot_determine` 与 `structured_data[].reading_state` 一致；`not_verified` 与 `uncertainty.unreadable_images` 点名的图/轴/缺项都必须在报告中可见。

## 8. 脚本资源表

| 资源 | 版本 | 安装方式 | 路径 | 来源 | 使用条件 |
|---|---|---|---|---|---|
| `scripts/common.py` | 2026-12-22 | 包内文本，无需安装 | `scripts/common.py` | 本包原创 | Python 3.10+（实测 3.14.6）；标准库；图像解码在无 Pillow 时退回纯标准库 PNG 解码 |
| `scripts/chart_prep.py` | 2026-12-22 | 同上 | `scripts/chart_prep.py` | 本包原创 | 标准库；Pillow 可选增强 |
| `scripts/chart_extract.py` | 2026-12-22 | 同上 | `scripts/chart_extract.py` | 本包原创 | 标准库；读取 `work/reading.json` 与 `inventory.json` |
| `scripts/chart_check.py` | 2026-12-22 | 同上 | `scripts/chart_check.py` | 本包原创 | 标准库；需先跑 prep/extract |
| `scripts/chart_assemble.py` | 2026-12-22 | 同上 | `scripts/chart_assemble.py` | 本包原创 | 标准库；需 prep/extract/check，输出 `data.csv` |
| `scripts/gain_compare.py` | 2026-12-22 | 同上 | `scripts/gain_compare.py` | 本包原创（对照基线内嵌） | 标准库；只读 `examples/minimal`，在临时目录生成 PNG，不联网 |
| `tests/selftest.py` | 2026-12-22 | 同上 | `tests/selftest.py` | 本包原创 | 标准库 + 临时目录；不写包内二进制 |
| `examples/minimal/` | 2026-12-22 | 文本示例 | `examples/minimal/` | 本包原创（示例，非正式案例结果） | 需运行 `make_minimal_png.py` 在临时目录生成 PNG（stdlib） |
| `references/reading-guide.md`、`reading-template.json` | 2026-12-22 | 文本参考 | `references/` | 本包原创 | 仅阅读 |
| Pillow（`PIL`） | 可选 | `python -m pip install pillow` | 运行时外部依赖 | 第三方（PIL） | 仅用于图像读取/颜色增强；无 Pillow 时包仍可运行 |
| PyMuPDF（`fitz`） | 可选 | `python -m pip install pymupdf` | 运行时外部依赖 | 第三方（MuPDF） | T1 当前不解析 PDF 正文；如输入 PDF 需先转图 |
