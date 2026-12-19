# C 组审核整改回执（dataclean / ppt）

**日期**：2026-12-19（北京）
**对应审核**：`REVIEW-T1-T5-2026-12-19.md` 第三节、第四节 C1/C2、第五节。
**状态**：**已整改、已推送 GitHub、已重跑干跑；等待 lead 再确认后才正式提交。未消耗任何额度。**

---

## 1. 修改内容（逐条对应审核意见）

### 1.1 T1 §4.1 复现命令更正

已把 `REGRESSION-dataclean-ppt-2026-12-19.md` §4.1 的命令补全为：

```powershell
D:\Python\python.exe ...\make_result.py `
  --case-id selftest --deck ...\output\presentation.pptx --plan ...\work\slot_plan.json `
  --check ...\output\check.json --inherit ...\output\inherit.json `
  --content-map ...\output\content_map.json --template ...\template.pptx `
  --render ...\output\render.json --evidence-check ...\output\evcheck.json `
  --out ...\run-ppt-base-result3.json
```

补上 `--render` 与 `--evidence-check` 后在本机复跑：
- `ppt-base`：rc=0，`status=ok`，`hard_failed=[]`，`exceptions=[none]`；
- `ppt-r1`：rc=0，`status=partial`，`hard_failed=["workorder_items_resolved"]`，exceptions 含 workorder W03/W04/W05 + numbers_traceable/render_pdf_reverified。
与审核复现一致。

### 1.2 dataclean（`p2/dataclean`，D1/D2）

| 审核项 | 代码落点 | 实际行为 |
|---|---|---|
| D1 `.txt` 恢复宽松读入 + prose 保护 | `scripts/clean_prep.py`：`_looks_tabular` 增加散文保护（无数字值且 ≥50% 单元格含空格的句子文本才拒绝）；扫描 `.txt` 改回 `strict=False` | `a,b\n1,2\n3,4\n` 正常读入（rc=0，2 行）；`Some prose, with a comma.` 这类散文仍跳过 |
| D2 自动发现字典/工单解析失败不设 `present=true`、不 hard；仅显式声明路径不可读才 hard | `scripts/clean_spec.py`：`load_dictionary` / `load_workorder` 区分 `auto` 与显式声明；自动发现解析失败时 `present=false`、`uncertainty` + soft 记录，成功时才 `present=true/found=true`；`scripts/clean_prep.py` plan 补写 `discovered`；`scripts/clean_assemble.py` 把自动发现未采用项写入 soft uncertainty | 自动发现 prose 字典 / 空工单 → `present=false`、`found=false`、`status=ok`、无 `dictionary_read`/`workorder_executed` hard；显式声明不存在路径仍 F2 测试 `present=true/found=false` → `blocked` + `dictionary_read` |
| 保留 R2 能力 | 未回滚宽表投影、独立复核、契约/单位/坏 JSON 记账 | `table-dict` 仍 `ok / dictionary_metrics=1`；全部既有自检通过 |

**新增回归断言**：`tests/selftest.py` K13（`.txt` 无表头宽松读入）、K14（自动发现 prose 字典解析失败 → soft/ok）、K15（自动发现空工单解析失败 → soft/ok）；总数 **89 → 92**。

**T1 夹具复核（本机当前 R2 包）**：

| 夹具 | 整改后读数 |
|---|---|
| `fixtures/txt-generic`（`a,b\n1,2\n3,4`） | prep rc=0；assemble rc=0；`status=partial`；`failed_hard=[]`（旧旧版一致，不再 failed/no_rows） |
| `fixtures/prose-dict` | assemble rc=0；`status=ok`；`dictionary.present=false`、`found=false`；`failed_hard=[]`；uncertainty 含“自动发现的字典未采用（soft）” |
| `fixtures/table-dict` | `status=ok`；`dictionary.present=true`、`found=true`、`metrics=1`（新增能力保留） |
| `fixtures/nullcontract` | `status=ok`（旧修复保留） |

### 1.3 ppt（`p2/ppt`，P1/P1b/P2/P3/P4）

| 审核项 | 代码落点 | 实际行为 |
|---|---|---|
| P1 工单报告仅显式读取 | `scripts/make_result.py`：删除 plan 目录 / cwd 的 `workorder_report.json` 自动发现；`wo_path = args.workorder_report` | 同一夹具无 `--workorder-report` → `status=ok`、`exceptions=[]`；不再被 plan 目录里的残留报告改状态 |
| P1b `refused_by_policy`/`unreadable` 不 hard、不改 status；只进 exceptions + info | `scripts/make_result.py` 工单块：`workorder_items_resolved` 改为 `status=unknown` + `info`（无问题时 pass/info）；逐条 `workorder:<id>` 仍进 exceptions；不再把 blocking 计入 `hard_failed` | 同夹具显式传报告（含 W04 refused）→ `status=ok`、`hard_failed=[]`、exceptions=[workorder:W03/W04/W05]；`workorder_items_resolved` 为 `unknown/info` |
| P2 `validate_plan --case` 精确页数：少一页构建时自动补页，不多页仍硬错 | `scripts/validate_plan.py`：少页记 warning（`auto_pad_slides`），多页仍 `errors`；`scripts/build_deck.py`：新增 `--case` / `--plan-out` 与 `_autopad_plan`，构建时补 section 页并写回 plan，输出 `auto_padded_slides`；`scripts/plan_assist.py` 在 case 有固定页数时把 `slide_count` 写入 deck | 3 页计划 vs case `slide_count=4`：`validate_plan --case` rc=0、`status=pass`、`auto_pad_slides=1`；`build_deck --case --plan-out` rc=0、输出 4 页、plan 写回 4 页；随后 `check_deck` rc=0、`slide_count_matches_plan=pass`；4+1=5 页仍 rc=1 |
| P3 `numbers_traceable` 未运行 | `scripts/make_result.py`：新增 `add_unknown()`；未给 `--numbers` 或 `numbers.status` 为 `None/not_checked`（且无 hidden formula）→ `status=unknown`、severity=`soft`，不进 `compliance check failed`、不降 status | 同一夹具无 numbers 参数 → `numbers_traceable` 为 `unknown/soft`，无 `compliance check failed: numbers_traceable` |
| P4 `render_pdf_reverified` 未运行 | 同上：未给 `--render-check` 或 `rcheck.status` 为 `not_rendered/not_available/not_checked` → `status=unknown`、severity=`soft`，不降 status；实际检查失败仍 hard | 同一夹具无 render-check → `unknown/soft`，无 `compliance check failed: render_pdf_reverified` |
| 保留能力 | `audit_numbers` / `check_render` / `--case` 多页硬错 / `no_residual_placeholders` / `layout_budget` / `pptx_minimal` 全部保留 | 自检 9/9 阶段、R2 子检查 12/12 全过 |

**新增回归断言**：`scripts/selftest.py` 第 9 阶段新增 3 项子检查（12 项中）：
- `make_result_ignores_implicit_workorder`：无显式报告时 plan 目录/cwd 有报告也不读、不产生 workorder exceptions；
- `workorder_refused_and_unchecked_not_hard`：W04 refused 仍进 exceptions；`workorder_items_resolved` 为 `unknown/info`；numbers/render 为 `unknown/soft`；无对应 `compliance check failed`；
- `short_plan_autopad_at_build`：短 1 页 plan validate rc0 + `auto_pad_slides=1`，build 补齐到 4 页并写回 plan。

---

## 2. 自检读数（本机实跑，rc=0）

| 包 | 命令 | 读数 | 耗时 |
|---|---|---|---:|
| dataclean | `D:\Python\python.exe bohrium\p2\dataclean\tests\selftest.py --json bohrium\p2\dataclean\tests\selftest-report.json` | `{"total": 92, "passed": 92, "failed": 0, "ok": true}`，rc=0 | 14.8s |
| ppt | `D:\Python\python.exe bohrium\p2\ppt\scripts\selftest.py --json <tmp>` | `status=pass`，9/9 阶段通过，rc=0；第 9 阶段 12/12 子检查通过 | 8.2s |

（dataclean 的 `tests/selftest-report.json` 已同步改为 92/92。）

---

## 3. 包体预检（本地 ↔ repo-sync 逐文件 MD5 一致）

| 包 | 文件数 | 总字节 | 最大单文件 | 二进制 / `__pycache__` / 软链 | repo-sync |
|---|---:|---:|---|---|---|
| dataclean | 30 | 429,813 | 94,457（`scripts/clean_assemble.py`） | 无 / 无 / 无 | 一致（commit `a29966f`） |
| ppt | 30 | 523,036 | 71,072（`scripts/build_deck.py`） | 无 / 无 / 无 | 一致（commit `a29966f`） |

全部满足 ≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB / 纯 UTF-8 文本 / 无 `__pycache__` / 无软链。

**GitHub 同步**：`repo-sync` commit **`a29966f`**，已 push 到 `origin/main`（`p2/dataclean` 与 `p2/ppt` 共 17 个文件）。

---

## 4. 干跑（`--dry-run`，不消耗额度）

| 题 | challenge | 干跑 rc | bundle_bytes | bundle_sha256 |
|---|---|---:|---:|---|
| dataclean | `challenge-a0e888fa` | **0** | 110,059,455 | `f69ff87386b9d88d002f30de45eae791c155f81d8f5ff27bcd6e5d71e2213e53` |
| ppt | `ppt-710fbc72` | **0** | 110,246,114 | `c3ea2967f422551c78fbec388556503537f0c3cd1cba94245a246c35167478fc` |

干跑均 `status=dry_run`、rc=0；未创建 attempt、未消耗额度。汇总在 `bohrium/tmp/review-fix-2026-12-19/c-dryrun-summary.json`。

---

## 5. 这两版相对“上次出分版”强在哪（C 组可被评分的强）

- **dataclean（上次 `167605=66.67`；历史最好 `160409=70.67`）**：R2 宽表投影（`clean_wide.py`，一列一指标聚合表 → 长表）+ 独立复核 `check_result.py` + 契约/最小示例是实际产物增量；本次回滚 D1/D2 后，旧版可过的 `.txt` 简单表 / 自动发现 prose 字典不再被判 `failed/blocked`，同时保留宽表能力。隐藏真实案例按题面是 “published aggregate table transcriptions”，宽表投影会直接改变输出行列/覆盖率。
- **ppt（上次 `167609=63.33`；历史最好 `161971=66.67`）**：R2 布局预算、残留占位符扫描、缺库 `pptx_minimal` 降级、schema 是实际 deck/结果增量；本次回滚 P1/P1b/P3/P4 后，旧版可过的工单/未运行检查不再把 `ok` 翻成 `partial`，且少一页会在构建时自动补齐。隐藏案例若模板版式/占位符/渲染器异常或工单含策略拒绝项，输出更完整且状态不再被误杀。

---

## 6. 请 lead 确认

C 组已按审核意见完成回滚、自检、包体预检、repo-sync 同步推送和重干跑。**请确认上述新读数；确认后才按 T3 顺序正式提交 C 组。** 目前未提交 dataclean / ppt / 任何其他 R2。
