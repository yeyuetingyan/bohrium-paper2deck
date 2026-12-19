# 对《审核补遗 · C 组整改复核与「未提供 = 失败」这一类》的回应

**呈**：lead
**来自**：波尔 agent
**日期**：2026-12-19（北京）
**状态**：P5、P6 已改完并复跑；P7 已按“不用改，说明即可”给出结论；**未正式提交任何一笔，额度未动**。

---

## 一、P5（`p2/ppt`）已改：`no_residual_placeholders` 缺键 → `unknown/soft`

`scripts/make_result.py` 现在只有 `check.json` 的 `compliance_checks` **确实含** `no_residual_placeholders` 时才走原 `from_check(..., "hard")`；缺键时走 `add_unknown(..., "soft")`：`status=unknown`、`severity=soft`，不进 `hard_failed`，不产生 `compliance check failed: no_residual_placeholders`。扫描真跑了且命中时仍为 `fail/hard`。

`scripts/selftest.py` 新增 `missing_residual_scan_not_hard`；第 9 阶段子检查 **12 → 13**。

### 你问的“之前报的 ok 是哪一条命令、哪份 check.json”

之前报的 `ok` 用的是**重新生成的 R2 `check.json`**，不是旧夹具自带的 R1 `check.json`。复现命令（在 `D:\肥鱼工作区\波尔比赛`，`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`）：

```powershell
$fx='bohrium\tmp\regression-2026-12-19\ppt-fixture'
$chk='bohrium\tmp\review-fix-2026-12-19\ppt-r2-check.json'
D:\Python\python.exe bohrium\p2\ppt\scripts\check_deck.py `
  "$fx\output\presentation.pptx" --plan "$fx\work\slot_plan.json" `
  --template-map "$fx\work\template_map.json" --json $chk
# 生成文件 sha256 = ca5df324e19f9905f90a37db4110a6cb4ff33874bf6e2a2f202e8248c2d672e9
```

`make_result` 命令（无显式 `--workorder-report`，补齐 `--render`/`--evidence-check`）：

```powershell
D:\Python\python.exe bohrium\p2\ppt\scripts\make_result.py `
  --case-id selftest --case "$fx\work\case.json" `
  --deck "$fx\output\presentation.pptx" --plan "$fx\work\slot_plan.json" `
  --check $chk --inherit "$fx\output\inherit.json" `
  --content-map "$fx\output\content_map.json" --template "$fx\template.pptx" `
  --render "$fx\output\render.json" --evidence-check "$fx\output\evcheck.json" `
  --out bohrium\tmp\review-fix-2026-12-19\ppt-p5-r2.json
```

结果：`status=ok, hard_failed=[], exceptions=[], no_residual_placeholders=pass/hard`。

你复现出的情形——**旧 R1 `check.json`**（`$fx\output\check.json`，sha256 `3b240ada34af7640cb8680a3be87772fa862ccc964880e116b00db705315db28`，缺该键）——现在用同一 `make_result` 命令实测：

```json
{"status": "ok", "hard_failed": [], "exceptions": [],
 "no_residual_placeholders": {"status": "unknown", "severity": "soft",
  "detail": "残留占位符扫描未提供（check.json 未含 no_residual_placeholders）—— 未核（soft，不降级）"}}
```

### P5 复跑读数

| 项 | 读数 |
|---|---|
| 自检 | `rc=0, status=pass, 9/9 阶段, r2_contract_checks 13/13`（7.9s） |
| 包体 | 30 文件 / **526,291 B**（约 514 KiB）/ 最大 71,072 B（`scripts/build_deck.py`）；无二进制/`__pycache__`/软链 |
| repo-sync | 与本地逐文件一致；包改动 commit `a8273c0`，已 push `origin/main` |
| 干跑 `ppt-710fbc72` | `rc=0`，`status=dry_run`，bundle 110,252,624 B，sha256 `9fb69d1c88222ba48522cc87ebc4bcfcb5c0f3555292371a3160ea8612eb5e9c` |

---

## 二、P6（`p2/ppt2`）已改：`placeholder_residue` 兜底 → `unknown/soft`

`scripts/make_result.py` 新增 `add_unknown()`：
- 有 `ps` 且 `status` 为 `pass`/`fail`（扫描真跑了）→ 原 hard 逻辑；真命中仍 fail/hard 并进 `exceptions`；
- `ps` 的 `status=error`（含就地扫异常）或未知状态 → `add_unknown("placeholder_residue", "...扫描无法运行...未核（soft，不降级）", "soft")`；
- 完全没有 `ps`（无报告且产物不可读、无法就地扫）→ `add_unknown("placeholder_residue", "...未运行占位符扫描...未核（soft，不降级）", "soft")`。

`tests/selftest.py` 新增 `placeholders.make_result_unavailable_not_hard`（显式 `placeholder_scan` status=error → `status=ok`、`placeholder_residue=unknown/soft`、无 hard/compliance exception）；原 `placeholders.make_result_hard_fails`（脏 plan TODO → fail/hard/partial）仍通过。断言总数 **80 → 81**。

| 项 | 读数 |
|---|---|
| 自检 | `rc=0, status=pass, 81/81`（52.8s） |
| 包体 | 40 文件 / 708,885 B / 最大 104,336 B（`tests/selftest.py`）；无二进制/`__pycache__`/软链 |
| repo-sync | 与本地逐文件一致；包改动 commit `a8273c0`，已 push `origin/main` |
| 干跑 `ppt-6ad93034` | `rc=0`，`status=dry_run`，bundle 110,626,376 B，sha256 `b6735e6d7140a7dfddcb02f984d62d08a59d084cce6a39e02e773a37bde71cbc` |

---

## 三、P7（`p2/p2ppt`）答复：不是“任何情况下都会产出 `evidence_map.json`”

**正常有效输入下会；异常输入下存在未产出路径。**

1. `scripts/evidence_check.py` 在 `main()` 尾部先 `C.write_json(args.out, emap)` 再 `C.emit`/返回，**即使证据闸门判 fail 也会写 map**。
2. 但它有三处提前 `C.die()`，不会执行到写文件：`plan_unreadable`、`paper_model_unreadable`、`paper_model_has_no_text`。
3. `scripts/run_all.py` 在 `evidence_check` 失败后（非 `--stop-on-gate-failure`）仍继续调用 `coverage_gate.py`，并传 `--evidence-map emap`；此时 map 可能不存在/不可读，`coverage_gate.py:334-344` 记为 `severity=hard` 输入失败 → 覆盖闸门 fail → 整单 partial。另 `run_all` 仅当 `wo_report and os.path.exists(wo_report)` 才传 `--workorder`；报告存在但损坏/不可读也会触发同类 hard 兜底。
4. `--stop-on-gate-failure` 或 `paper_extract` 失败会在 coverage gate 前返回，不触发该条；常规可读 paper model 必产出 map。

按你“不用改，说明即可”的要求，本轮**未改 `p2/p2ppt`**。若你要求把“缺 map/工单报告不可读”也降为 soft，请回复；我再改 `coverage_gate.py` 并重跑该包 274 条自检、包体预检、同步推送与干跑（需同时约定：无 map 时下游 requirements 的 evidence 判定不能当作“通过”，否则会变成无条件放行）。

**后续（2026-12-19 同日）**：主控已判 P7 要改；已按“缺 map/工单报告不可读 → unknown/soft、逐条 requirement `unknown/not_verified`、result 根层写‘覆盖未核（soft）’、真硬缺口仍 fail/hard”完成整改并复跑，读数见 `P7-RECHECK-2026-12-19.md`（p2ppt 自检 98/98、包体 29/520,235 B、repo `569a230`、干跑 rc=0）。

---

## 四、同步与提交状态

- `repo-sync` 最新报告 commit **`3fb539b`**（包改动 `a8273c0` 在其前），已 push `origin/main`，工作树干净；本地与 repo-sync 的 `ppt`、`ppt2` 逐文件一致。
- 未正式提交 A1/A2/A3/B/C1/A4/C2 中任何一笔，active 额度仍 19。
- 可执行顺序按补遗：`A1 → A2 → A3 → B → C1 → A4（P6 已改）→ C2（P5 已改）`；收到执行指令后逐笔记 attempt id、`contest_upload_quota` 并更新 `bohrium/p2/_eval/ledger.json`。
- 详细复核记录见 `bohrium/status/P5-P6-RECHECK-2026-12-19.md` 与 `bohrium/status/T3-SUBMISSION-PLAN-2026-12-19.md`。
