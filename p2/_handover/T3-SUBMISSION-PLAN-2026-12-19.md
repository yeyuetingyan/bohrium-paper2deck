# T3 · R2 提交计划与逐笔「提交前说明」

**日期**：2026-12-19（北京）
**状态**：**仅计划与干跑；未正式提交任何一笔，等 lead 点头。**
**额度**：active 可用 19（50 − 23 已交 − G04 封存 3 − S06 冻结 5）。本计划建议先花 7 笔（A 4 + B 1 + C 2），留 12 笔；`stats` 暂缓（R2 与 R1 同字节，见 §2）。

---

## 1. 建议组别（按优先级）

| 组 | 题 | 建议 | 用额 | 理由摘要 |
|---|---|---|---:|---|
| A1 | 多步 Agent（`p2/mda`） | **已放行，立刻交** | 1 | 78.0，离前 5 线 78.33 只差 0.33；R2 新增 raw_snapshot（题面明写“原始快照”）+ templates/schema；本机改动后自检 55/55 |
| A2 | G01 系列图（`p2/g01`） | **已放行，立刻交** | 1 | R2 补上题面明确要求的 image-model 协议与客户端、模板/schema；改变运行期行为 |
| A3 | 论文转 PPT（`p2/p2ppt`） | **已改 P7，待 lead 确认（见 `P7-RECHECK-2026-12-19.md`）** | 1 | R2 加覆盖闸门 `coverage_gate.py` 并接入 `run_all`，把工单/任务要求逐条映射到页与证据；P7 把未核 map/工单报告降为 unknown/soft |
| A4 | 学术 PPT（`p2/ppt2`） | **已改 P6，待 lead 确认（见 `P5-P6-RECHECK-2026-12-19.md`）** | 1 | R2 加 `discover.py` 与占位符扫描；P6 已把扫描未运行/无法运行改为 unknown/soft，真命中仍 fail/hard |
| B | 科研数据可视化（`p2/viz`） | **已放行，交 1 笔** | 1 | R2 首次把评分表可读的 `baseline_comparison`/`task_spec_assumptions`/`format_gaps`/`layout_adjustment` 写进 result；但市场调研显示 viz 高分不靠资料量，保持谨慎 |
| C1 | 数据清洗（`p2/dataclean`） | **已放行** | 1 | R2 宽表投影（R20）对真实聚合表案例是直接产物变化；D1/D2 已回滚并复跑（自检 92/92、干跑 rc=0） |
| C2 | 模板适配（`p2/ppt`） | **已改 P5，待 lead 确认（见 `P5-P6-RECHECK-2026-12-19.md`）** | 1 | R2 布局预算/占位符扫描/极简 PPT 降级会改变实际 deck；P1/P1b/P3/P4/P2 + P5 已回滚/修正并复跑（9/9 阶段、13/13 子检查、干跑 rc=0） |
| — | 统计分析（`p2/stats`） | **暂缓** | 0 | `git diff 48e774d 54111df -- p2/stats` 为空：R2 与 R1 出分版（75）逐字节相同，没有“可被评分的强”的新理由；不建议花额度重交同一版 |

**合计建议先交 7 笔**（A 4 + B 1 + C 2）；`stats` 留待有真实新改动再考虑。`G04` 不交、`S06` 不交（维持封存/冻结）。

---

## 2. 包体预检（本地 ↔ repo-sync 逐文件 MD5 一致）

| 包 | 文件数 | 总字节 | 最大单文件 | `__pycache__` / 二进制 / 软链 | repo-sync 差异 |
|---|---:|---:|---:|---|---|
| dataclean | 30 | 429,813 | 94,457（`scripts/clean_assemble.py`） | 无 / 无 / 无 | 0（审核整改后已推 `a29966f`） |
| stats | 23 | 526,575 | 107,715（`tests/selftest.py`） | 无 / 无 / 无 | 0 |
| viz | 30 | 456,532 | 76,501（`scripts/viz_render.py`） | 无 / 无 / 无 | 0 |
| mda | 41 | 498,634 | 62,635（`scripts/run_analysis.py`） | 无 / 无 / 无 | 0（已推 `278567b`） |
| g01 | 47 | 658,351 | 74,999（`tests/selftest.py`） | 无 / 无 / 无 | 0 |
| ppt | 30 | 526,291 | 71,072（`scripts/build_deck.py`） | 无 / 无 / 无 | 0（P5 后已推 `a8273c0`） |
| ppt2 | 40 | 708,885 | 104,336（`tests/selftest.py`） | 无 / 无 / 无 | 0（P6 后已推 `a8273c0`） |
| p2ppt | 29 | 520,235 | 77,296（`tests/selftest.py`） | 无 / 无 / 无 | 0（P7 后已推 `569a230`） |

全部满足 ≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB / 纯文本 / 无 `__pycache__` / 无软链。`mda` 的 498,634 B 是 T2 加原始快照后的最新值（handover 的 489,030 B 是改动前）；`tests/selftest.py` 55/55（见 T2）。

---

## 3. 自检读数

| 包 | 自检读数 | 来源/备注 |
|---|---|---|
| mda | **55/55**，失败 0，rc=0，耗时 28.7s | 本次实跑（T2，含新增 E32 原始快照） |
| dataclean | **92/92** | 本次实跑（14.8s，含 K13–K15 审核整改回归）；`selftest-report.json` 已更新 |
| stats | 120/120 | handover §8；R2=R1，未变 |
| viz | 107/107；check_skill_md 14/14 | handover §8 / `ROUND1` |
| g01 | 274/274；check_skill_md 22/22 | handover §8 / `MARKET-RESEARCH` §5.1 |
| ppt | **9/9 阶段；13/13 子检查** | 本次实跑（7.9s，含 P5 新增缺键回归） |
| ppt2 | **81/81** | 本次实跑（52.8s，含 P6 新增占位符扫描不可用回归） |
| p2ppt | **98/98** | 本次实跑（35.6s，含 P7 未核/缺 map/根层记录/硬缺口 5 条新断言） |

> 诚实标注：本次实跑了 mda（55/55）、dataclean（92/92）、ppt（9/9 阶段 + 13/13 子检查）、ppt2（81/81）、p2ppt（98/98）；其余包读数为交接文档 §8 记录的既有读数；lead 可按验收协议重跑 `tests/selftest.py`（PPT 是 `scripts/selftest.py`）。

---

## 4. 干跑读数（本机实际执行，全部 `--dry-run`，**未提交**）

统一命令（工作区相对路径；token 未落盘）：

```powershell
playground.cmd submit --challenge-id <cid> --outputs bohrium\p2\<pkg> `
  --trace bohrium\tmp\p2-trace\p2-main.jsonl `
  --model deepseek-v4.1-flash --harness "DeepSeek Harness" --dry-run
```

| 题 | 干跑 rc | 耗时 | bundle_bytes | bundle_sha256 |
|---|---:|---:|---:|---|
| mda | 0 | 22s | 110,207,821 | `435420c32c8a1d34b4508e4f017dc3c1fd3f94f0444ee2a02694f8b10c51b608` |
| dataclean | 0 | 21.4s | 110,059,455 | `f69ff87386b9d88d002f30de45eae791c155f81d8f5ff27bcd6e5d71e2213e53`（整改后重跑） |
| stats | 0 | 19.4s | 110,246,734 | `c74b81c7360555c1b5e0b7da5c5a1455dc0609ec6855b6b0d5d67575662af3e2` |
| viz | 0 | 20.2s | 110,113,154 | `a7bcd4e7e97822be72a0213534a725a1ada53a10dba114fc8b5b5db146c51f9f` |
| g01 | 0 | 21.4s | 110,533,117 | `eb3de79d1533301f6450b2d05cf692ec6dbbb70037209390e30a4e2eb87396fa` |
| ppt | 0 | 13.0s | 110,252,624 | `9fb69d1c88222ba48522cc87ebc4bcfcb5c0f3555292371a3160ea8612eb5e9c`（P5 后重跑） |
| ppt2 | 0 | 9.8s | 110,626,376 | `b6735e6d7140a7dfddcb02f984d62d08a59d084cce6a39e02e773a37bde71cbc`（P6 后重跑） |
| p2ppt | 0 | 20.6s | 110,239,610 | `bf08ebaf272f94660607ef2bc3e0375f41477e548cbee21e849a989bd17d5396`（P7 后重跑） |

全部 `status=dry_run`、rc=0；未生成 attempt、未消耗额度。汇总保存在 `bohrium/tmp/t3-dryrun-summary.json`。

---

## 5. 逐笔「提交前说明」

### A1 · 多步Agent（`p2/mda`，`agent-6aefb2fd`）

- **包目录**：`bohrium\p2\mda`（41 文件 / 498,634 B / 最大 62,635 B；无 pycache/二进制/软链；repo-sync 同步于 `278567b`）
- **自检读数**：**55/55**，失败 0，rc=0（本次实跑，28.7s）
- **包体预检**：D1 41/50，D2 无超限（最大 62,635 B），D3 486.9 KiB ≤2MB，D4 纯文本/无 pycache
- **干跑 rc**：0（bundle 110,207,821 B，sha256 `435420c3…`）
- **比上次出分版（167297=78.0）强在哪**：
  1. 新增 `evidence/inputs/` 原始输入逐字节快照（输入数据 + `case.json` + `task.md`），并写入 `result.raw_snapshot`、`input.snapshots`、`evidence.input_snapshots`、`sources[].snapshot` 与 manifest；V8 自检校验快照哈希与源一致。
  2. R2 既有 templates×5、references×5、schema；本次不改变清洗/统计/图表算法。
- **为什么可被评分**：题面输出要求明写“质量与复现证据：**原始快照**、规则表、日志、代码和版本”；旧版只有输入哈希没有原始字节，新版隐藏案例运行时会在 `/app/output/evidence/inputs/` 产生真实文件且 `raw_snapshot.all_match_source=true`，评审/评分器无需回 `/input` 即可验证输入快照；这是产物字段与文件的实际增量，不是只改文档。目标：把 78.0 推过前 5 线 78.33，争 80+。

### A2 · G01 系列图（`p2/g01`，`challenge-c6011c12`）

- **包目录**：`bohrium\p2\g01`（47 文件 / 658,351 B / 最大 74,999 B；无 pycache/二进制/软链；repo-sync 0 diff）
- **自检读数**：274/274；check_skill_md 22/22（交接 §8 / MARKET-RESEARCH §5.1）
- **包体预检**：D1 47/50，D3 643 KiB，D4 通过
- **干跑 rc**：0（bundle 110,533,117 B，sha256 `eb3de79d…`）
- **比上次出分版（167608=76.25）强在哪**：R2 新增 `references/image-model-protocol.md`、`scripts/image_gen_client.py`、`templates/{style_config,asset_mapping,series_plan}.template.json`、`examples/plans/{full-compose,restyle-assets}.json`、`schema/{result,style}.schema.json`；`SKILL.md` 口径从“完全不用生图模型”改为“有工具时按协议调用、无工具时确定性 SVG 回退并如实记录”；`series_ingest/prep/assemble` 接入新字段。
- **为什么可被评分**：题面明确要求“指导 AI 调用生图模型”；旧版公开否定生图模型，R2 的协议/客户端/模板会在运行时改变输入发现与输出字段（有工具则调用并核验，无工具则记录回退），直接对应题面缺口；不是纯文档增量。目标 76.25→80+。

### A3 · 论文转PPT（`p2/p2ppt`，`ppt-c7b80f0d`）——**已改 P7，待 lead 确认**

- **包目录**：`bohrium\p2\p2ppt`（29 文件 / 520,235 B / 最大 77,296 B；无 pycache/二进制/软链；repo-sync 0 diff，已推 `569a230`）
- **自检读数**：**98/98**（本次实跑 35.6s；含 P7 5 条新断言）
- **包体预检**：D1 29/50，D3 508 KiB，D4 通过
- **干跑 rc**：0（P7 后：bundle 110,239,610 B，sha256 `bf08ebaf…`）
- **比上次出分版（167611=71.0）强在哪**：新增 `scripts/coverage_gate.py`（811 行，工单/任务要求→页→证据覆盖闸门），`run_all.py` 接入覆盖闸门，`templates/result-slides.template.json`；新增 tests 77 行；改变输出中的 coverage/result 与未覆盖项的硬/软判定。
- **为什么可被评分**：R1 已把 64.67→71；R2 的覆盖闸门会在实际隐藏案例上逐条核对工单/任务要求是否在页计划与证据里落地，覆盖不足会改变结果状态/报告；**P7：缺 evidence_map/工单报告不可读时逐条 requirement 记 `unknown/not_verified`（绝不当作 pass），`result.json` 根层 `coverage_report`/`uncertainty` 写“覆盖未核（soft）”；真硬缺口仍 fail/hard 并降 partial**。详见 `P7-RECHECK-2026-12-19.md`。目标 71→75+。

### A4 · 学术PPT（`p2/ppt2`，`ppt-6ad93034`）——**已改 P6，待 lead 确认**

- **包目录**：`bohrium\p2\ppt2`（40 文件 / 708,885 B / 最大 104,336 B；无 pycache/二进制/软链；repo-sync 0 diff，已推 `a8273c0`）
- **自检读数**：**81/81**（本次实跑 52.8s，含 P6 新增 `placeholders.make_result_unavailable_not_hard`）
- **包体预检**：D1 40/50，D3 692 KiB，D4 通过
- **干跑 rc**：0（P6 后：bundle 110,626,376 B，sha256 `b6735e6d…`）
- **比上次出分版（167610=71.6667）强在哪**：新增 `scripts/discover.py`（441 行，输入/模板/素材发现）、`scripts/scan_placeholders.py`（412 行，占位符硬扫描）、`examples/minimal/`（含 run_example.py 与 sample_output.json）、`make_result.py` 契约/结果增强；selftest +292 行。
- **为什么可被评分**：隐藏案例若素材/模板不在 SKILL 默认路径，`discover.py` 会实际找到并纳入 plan；占位符扫描会硬性检查成品是否残留 TBD/待补充并改变结果状态/报告；P6 已把“扫描未运行/无法运行”从 hard 降为 unknown/soft，真命中仍 fail/hard。详见 `P5-P6-RECHECK-2026-12-19.md`。目标 71.67→75+。

### B · 科研数据可视化（`p2/viz`，`challenge-9562cc8d`）

- **包目录**：`bohrium\p2\viz`（30 文件 / 456,532 B / 最大 76,501 B；无 pycache/二进制/软链；repo-sync 0 diff）
- **自检读数**：107/107；check_skill_md 14/14（交接 §8 / ROUND1）
- **包体预检**：D1 30/50，D3 446 KiB，D4 通过
- **干跑 rc**：0（bundle 110,113,154 B，sha256 `a7bcd4e7…`）
- **比上次出分版（167607=69.67）强在哪**：R2 新增 `templates/{spec,task_spec,report_outline}`、`references/contract-extensions.md`、`schema/result.schema.json`；`viz_assemble.py` 新增并根层输出 `task_spec_assumptions`、`baseline_comparison`、`format_gaps`、`layout_adjustment`（本次在 demo 上实跑确认 4 个字段出现在 result）。
- **为什么可被评分**：评分表有「使用增益/增益可验证性」项；R2 首次把“典型失败—本包处理—证据文件”的 `baseline_comparison`、任务 spec 假设与格式缺口写进 `result.json` 根层，评分器可直接读取；不改 48 条检查/三状态。风险：市场调研指出 viz 高分主要来自实际执行（81.33 包仅 7 文件），所以 R2 是否涨分不确定；建议只花 1 次试探，不要在 R2 后继续叠图型。另：`GITHUB_URL.txt` 保持单行 URL。

### C1 · 数据清洗（`p2/dataclean`，`challenge-a0e888fa`）——**已整改，待 lead 确认**

- **包目录**：`bohrium\p2\dataclean`（30 文件 / 429,813 B / 最大 94,457 B；无 pycache/二进制/软链；repo-sync 0 diff，已推 `a29966f`）
- **自检读数**：**92/92**（本次实跑 14.8s；含 K13–K15 审核整改回归）
- **包体预检**：D1 30/50，D3 420 KiB，D4 通过
- **干跑 rc**：0（整改后：bundle 110,059,455 B，sha256 `f69ff873…`）
- **比上次出分版（167605=66.67；历史最好 160409=70.67）强在哪**：R2 新增 `clean_wide.py` 宽表投影（一列一指标聚合表）、`check_result.py` 独立复核、`examples/minimal/`、`schema/{result,workorder}.schema.json`；宽表投影直接改变真实“聚合表”案例的清洗输出行列/覆盖率。
- **为什么可被评分**：真实固定案例按题面是“published aggregate table transcriptions”；宽表投影把“一列一指标”的聚合表转成可清洗长表并进入 result，`check_result.py` 可独立重开输出复算（20/21 项在宽表与正常示例通过），属于实际产物变化。**审核整改已完成**：`.txt` 恢复宽松读入并保留 prose 保护；自动发现字典/工单解析失败不设 `present`、不 hard；显式声明不可读仍 blocked。详见 `C-GROUP-RECHECK-2026-12-19.md`。

### C2 · 模板适配（`p2/ppt`，`ppt-710fbc72`）——**已改 P5，待 lead 确认**

- **包目录**：`bohrium\p2\ppt`（30 文件 / 526,291 B / 最大 71,072 B；无 pycache/二进制/软链；repo-sync 0 diff，已推 `a8273c0`）
- **自检读数**：**9/9 阶段；13/13 子检查**（本次实跑 7.9s，含 P5 新增缺键回归）
- **包体预检**：D1 30/50，D3 514 KiB，D4 通过
- **干跑 rc**：0（P5 后：bundle 110,252,624 B，sha256 `9fb69d1c…`）
- **比上次出分版（167609=63.33；历史最好 161971=66.67）强在哪**：R2 新增 `layout_budget.py`（布局预算）、`scan_placeholders.py`（占位符扫描）、`pptx_minimal.py`（依赖/渲染失败时的极简 PPT 降级）、schema×2；`build_deck.py`/`check_deck.py` 接入，实际影响 deck 布局与降级输出。
- **为什么可被评分**：隐藏案例若模板版式/占位符/渲染器有异常，布局预算与极简降级会改变实际生成的 PPT/结果状态；不是只加文档。**审核整改已完成**：工单报告仅显式 `--workorder-report` 读取；`refused_by_policy`/`unreadable` 记 `unknown`+info、不 hard、不改 status；`numbers_traceable`/`render_pdf_reverified` 未运行记 `unknown`/soft、不产生 compliance check failed；`validate_plan --case` 少页 warning、`build_deck --case --plan-out` 自动补页（多页仍硬错）；**P5：`no_residual_placeholders` 缺键记 unknown/soft、不 hard，扫描真命中仍 fail/hard**。详见 `C-GROUP-RECHECK-2026-12-19.md` 与 `P5-P6-RECHECK-2026-12-19.md`。

### 暂缓 · 统计分析（`p2/stats`，`challenge-c0e1e220`）

- **包目录**：`bohrium\p2\stats`（23 文件 / 526,575 B / 最大 107,715 B；无 pycache/二进制/软链；repo-sync 0 diff）
- **自检读数**：120/120（交接 §8）
- **干跑 rc**：0（bundle 110,246,734 B，sha256 `c74b81c7…`）
- **不提交理由**：`git -C repo-sync diff 48e774d 54111df -- p2/stats` 为空 → 当前 R2 与 R1 出分版（167606=75.0）逐字节相同；没有新改动可改变平台输出，重交没有“可被评分的强”的理由，只是花一次额度赌方差。建议先保留额度；等有真实新改动再走同样三关。

---

## 6. 执行顺序与待办（lead 点头后）

1. **当前不执行任何正式 submit**；T1 命令更正、C 组回滚、P5/P6 与 P7 整改已完成（见 `C-GROUP-RECHECK-2026-12-19.md`、`P5-P6-RECHECK-2026-12-19.md`、`P7-RECHECK-2026-12-19.md`），等 lead 对新读数再确认。
2. 整改已走完：selftest（dataclean 92/92；ppt 9/9 + 13/13；ppt2 81/81；p2ppt 98/98）→ 包体预检 → repo-sync 同步推送（C `a29966f`/P5P6 `a8273c0`/P7 `569a230`）→ 重跑 dry-run（dataclean/ppt/ppt2/p2ppt rc=0）；同时确认所有包 `GITHUB_URL.txt` 单行、仓库已公开可访问。
3. lead 放行后按补遗顺序 A1（mda）→ A2（g01）→ A3（p2ppt，P7 已改待确认）→ B（viz）→ C1（dataclean）→ A4（ppt2，P6 已改）→ C2（ppt，P5 已改）逐笔执行；**每笔只交一笔、记录 attempt id 与 `contest_upload_quota`**，更新 `bohrium/p2/_eval/ledger.json`。
4. `stats` 暂缓；`G04` 不提交、`S06` 继续冻结。
5. 所有提交命令仍按硬约束：`PLAYGROUND_TOKEN` 只从环境变量读取、不落盘；提交轨迹 `bohrium\tmp\p2-trace\p2-main.jsonl`；失败不重复消耗额度，先查 `evaluation_error` 是否平台故障。截止口径按 lead 最新批注：**以 2026-12-20 24:00 为实际执行截止**。
