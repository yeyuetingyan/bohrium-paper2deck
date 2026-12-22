# STATUS · t1-chartparse

- 更新日期：2026-12-22
- 状态：**作者自检 + 独立盲验（R1/R2/R3 最终结论：通过）+ 包体预检均已完成；未提交（任何情况下不得由本包作者提交）**。
- 任务：`bohrium\status\TASK-T1-chartparse-2026-12-22.md` / TASK-P3-INDEX T1。

## 已完成

1. 包体：`bohrium\p3\t1-chartparse\`
   - `SKILL.md`（合法 YAML `name: chart-data-extraction` + 单行 `description`、编号 `## Workflow`、7 条 `## Validation`、`## Failure modes`）
   - 脚本：`scripts/common.py`、`chart_prep.py`、`chart_extract.py`、`chart_check.py`、`chart_assemble.py`
   - 测试：`tests/selftest.py`
   - 说明：`README.md`、`SUBMISSION.md`、`references/reading-guide.md`、`references/reading-template.json`
   - 示例：`examples/demo/`（合成夹具 + 纯文本 PNG 生成脚本 + 示意说明；运行方法见该目录 README）
   - `GITHUB_URL.txt`：指向计划发布路径 `.../p3/t1-chartparse`（需 lead 发布到 repo-sync 后才可打开；本作者未动 `repo-sync\`）
2. 自检：`tests/selftest.py` → **27/27 checks passed，rc=0**。
   - 正例：480×320 合成图（6 个带误差线点，轴 x 60..440 = 0..10 s，y 280..40 = 0..100 mV）+ CSV 原表；6 点全按像素标定反算（首点 x≈2.105263，y≈33.333333）；`chart_check.py` 9/9 通过；`status=ok`。
   - 反例：40×40 合成坏图 `bad_chart.png` 判 `too_small:40x40`/`readable=false`、无 points、`status=blocked`、报告/`not_verified` 点名；无法解码的 `corrupt_scan.png` 记 `decode_failed`，assemble 不再崩溃。
   - 负向注入：`x_claimed` 篡改、只改上报 `x=999.0`（不改像素/标定）、坏图塞假点均被 `chart_check` 非零点名；清空表格 columns、抹掉坏图 unreadable、无 `reading.json` 输出 `partial` 且 `axes=None` 不崩溃。
   - 变异测试：临时把 `MIN_WIDTH/MIN_HEIGHT` 改为 1 后 40×40 坏图翻成 readable；关闭 reported-value 比对后作者自检变红（R2 独立复验验证），证明阈值/断言不是永绿。
3. 盲验修复记录（`bohrium\status\BLIND-T1-chartparse-2026-12-22.md`，含 R1 五节 + R2 复验）：
   - R1 P0-1 已修：`chart_check` 同时校验上报 `x/y` 与标定值容差（`*_reported_value_out_of_tolerance`）。
   - R1 P0-2 已修：assemble 报告宽度用 `%s`/`?`，`decode_failed`/0 字节图不崩溃。
   - R1 P0-3 已修：无 reading/PDF-only 时 `axes=None`，`chart_check` 不再误报 `axis_calibration_recomputable`。
   - R1 P1 已修：extract/check 容差公式统一（raw span）、reading.image 错名不静默替换、报告表行数 `n_table_rows`、未跑 check 直接 assemble 不再 `status=ok`；R2 残留的 fake-main `unreadable_images/summary.n_unreadable`、invalid reading 文案、报告缺图行已修。
4. 包体预检（作者计数，最终）：**19 文件，总 99,610 B，最大单文件 16,848 B（scripts/common.py）**；无二进制扩展名、无 `__pycache__`、无符号链接；≤50 文件 / ≤500 KB 单文件 / ≤2 MB 总量 / 纯文本全部通过。
5. 示例端到端：`examples/demo` 生成 PNG 后 `chart_prep` 7 files/1 image/1 table、`chart_check` 9/9、`status=ok`；两点 `(5.0,50.0)`、`(8.333333,72.222222)`。

## 待办 / 未完成

- [x] R3 快速复验已完成：独立盲验最终结论 **通过**（`bohrium\status\BLIND-T1-chartparse-2026-12-22.md` R3 节；27/27 rc=0、包体与当时 STATUS 一致；R3 后仅 STATUS 文案变化，代码未变）。
- [ ] Lead 复核 + 包体预检确认；GitHub 发布与链接生效由 lead 在 `repo-sync\` 处理（作者未触碰 `repo-sync\`）。
- [ ] 提交：按用户指示 **一次都不要提交**；仅 lead 可通过 `tools\submit-locked.py` 操作。

## 已知边界

- 读数依赖 Agent 在 `work/reading.json` 中记录的真实视觉读数；脚本核验像素/刻度/颜色自洽，不能证明语义读对。
- 不自动 OCR、不拟合曲线、不解析 `.xlsx`；多面板只选一张主图，其余保留事实并可被点名。
- 不联网；不补造页码/图注/表格；缺失项写 `not_verified`。
