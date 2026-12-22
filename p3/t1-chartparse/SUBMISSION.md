# SUBMISSION · chart-data-extraction

## 好任务

科研图表往往只以图片形式出现在论文里：审稿人、复现者和数据整理者需要把点位、误差线、坐标轴、单位与原表变成可复算数据，同时说清“哪些值是从像素读出来的、哪些图根本读不了”。通用 Agent 容易直接“看图说话”给出漂亮数字，却省略像素定位、轴标定和不确定性，遇到低分辨率/空白图也照样编出一串点。本题要求的是带证据链、可复算、敢于标 unreadable 的图表解析 Skill。

## 好作品

四步流水线 + 严格独立复核：

- `chart_prep.py`：盘点输入，解码图像，算尺寸/sha256/可读性问题/颜色簇/疑似轴线；解析所有 CSV/TSV/JSON/Markdown 原表（保留行列、哈希与行号）。
- `chart_extract.py`：读取 Agent 真实查看图像后写的 `reading.json`，按轴刻度做最小二乘线性/对数标定，逐点反算 `x/y`；核对像素边界、声明值容差、像素邻域颜色；无 `reading.json` 时只写模板并输出 `partial`，绝不自动猜轴或补点。
- `chart_check.py`：9 项独立检查，包括所有不可读图必须被点名、不可读图上不得存在点、轴标定可重算、点位声明值与像素标定不得矛盾、每点有 pixel locator、原表行列完整；硬失败非零退出并点名。
- `chart_assemble.py`：输出 `result.json`（镜像 `case.json.output_contract`）与 `report.md`，列出轴/单位/刻度、series 点位表、原表清单、`not_verified` 与限制。

硬边界：`bad_chart.png` 这类 <160×120、空白或无法解码的图，必须 `unreadable` + `readable=false` + `series=[]` + `status=blocked/partial`，且文件名与原因在 `result.json.not_verified` 和 `report.md` 中出现。不存在“图不清就按上下文补一个 0–100 轴”的路径。

## 好效果

- 自检 `tests/selftest.py`：27/27 通过、rc=0。现场生成 480×320 好图（带轴与 6 个误差线点）、40×40 坏图 `bad_chart.png` 与无法解码的 `corrupt_scan.png` 三张夹具；好图 6 点全部反算（首点 `[140,200] → x≈2.105263, y≈33.333333`），坏图被点名 `too_small:40x40` 且无点产出，坏图/损坏图都出现在报告且组装不崩溃。
- 负向注入：把好图首点 `x_claimed` 改成 20.0，`chart_check.py` 非零并点名 `x_claim_out_of_tolerance` + `red`；只改上报 `x=999.0`（不改像素/标定）非零并点名 `x_reported_value_out_of_tolerance`；在坏图上塞入 `verified=true` 假点，非零并点名 `unreadable_has_no_fabricated_points` + `bad_chart.png`。
- 变异测试：临时把 `MIN_WIDTH/MIN_HEIGHT` 降为 1 后，40×40 坏图翻成 readable，证明阈值和断言都在工作，不是固定绿灯；无 `reading.json` 时全流程不崩溃并输出 `partial` + `axes=None`。
- 对使用者：点位表可直接对照原图像素复核；`verified=false` 与 `not_verified` 把“视觉不确定”留在流程里，而不是伪装成精确数据；原表与来源哈希可追溯，满足可复核要求。
- 边界透明：不自动 OCR/不拟合曲线；对数轴、多面板、缺失页码/图注、xlsx 等都在 `uncertainty`/`not_verified` 明确暴露。
