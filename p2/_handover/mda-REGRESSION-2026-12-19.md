# mda 回归取证（2026-12-19）

**对象**：`agent-6aefb2fd`（多步数据分析 Agent）  
**对照**：R1 attempt `167297` = **78.0**（2026-12-17 09:29 提交，12-18 出分） vs R2 attempt `170492` = **71.3333**（2026-12-19 15:34 提交，15:54 出分）  
**硬约束执行情况**：本轮**未执行任何 `playground submit`，额度未动**；`bohrium/p2/mda` 本体未改，41 个文件 MD5 清单前后 SHA256 均为 `BAA49A5672E7FF04874E03E64EEF01266952475C8DED5BA5F538F46DF043B9D6`，最新 mtime 仍为 `2026-12-18T22:23:52`；所有试跑均用 git 历史导出到 `tmp` 的副本。  
**证据目录**：`bohrium/tmp/mda-regression-2026-12-19/`（说明见该目录 `README.md`）。平台 attempt 只读记录、原始输出、diff、夹具、脚本与日志均在目录内。

---

## 0. 结论摘要

1. **版本口径先纠正**：`167297` 实际提交的包是 `155a5ad`（30 文件 / 411,441 B），**不是**任务单里写的 `48e774d`（30 文件 / 466,699 B）。`48e774d` 的提交时间是 12-17 14:31，比 167297 的提交时间 09:29 晚 5 小时。`bohrium/p2/_eval/r1-package-sha256.json` 的 mda 30 条哈希全部匹配 `48e774d`，但该文件生成于 12-18 10:16，是 round1 收尾代码快照，不能代表 167297 实际提交字节。为避免口径歧义，本报告同时给出两对 diff：
   - 实际提交：`155a5ad → 278567b`（24 文件，+2129/−282）；
   - 若以任务单的 `48e774d` 为基线：`48e774d → 278567b`（20 文件，+747/−23，即 `54111df` 与 `278567b` 的后续增量）。
2. **在题面披露的三类 UCI 同结构夹具上，R2 的核心分析结果与 R1 完全一致**：Iris 150、Wine 178（SQLite）、Concrete 1030 均 `status=ok`、`verify.ok=true`，`statistics` 与 `results/cleaned.csv` 的 SHA256 逐个相同；R2 只多了 2 张图（8→10）和 raw snapshot 等证据字段。R2 同时把无表头 `bezdekIris.data` 从 R1 的 `partial`（V4 fail）修为 `ok`。
3. **发现两条可复现的 R1→R2 行为回归，但都不能在正常 UCI 夹具上触发**：
   - 声明为数据集的路径若文件名含文档词（如 `task_data.csv`，`mda_case.py:186`），R2 会把它当说明文件跳过，`status=ok → blocked`；R1 正常读入。官方三案例真实文件名未获得（**未验证**是否命中）。
   - 快照目录不可写/被同名文件占用时，R2 记录 `input_snapshot_failed` 并让 V8 自检 fail，`status=ok → partial`；R1 无快照逻辑仍为 `ok`。正常新建 `/app/output` 下不会触发，但说明 V8 把“未产出快照”直接当作硬失败。
4. **没有找到能把 170492 的 −6.67（三案合计 −20）归因到 R2 代码的机制**。平台 attempt 日志仅题主可读（`playground attempt logs 170492` 返回 rc=3 权限拒绝），没有分案例分数；历史同包重交出现过 60→76→65→70→82 的波动。按现有证据，**方差/不可见评测差异是主要剩余解释**，但不能把这句当作已被证实的事实。
5. **建议本轮按“3. 不动”处理**：不整包回滚，也不原样重交当前 170492。若 lead 决定把剩余额度再交一次，则按第 5 节的局部修正做（保留快照与 round1 修复，只修两条回归 + 一个图表字段漏出），不要回滚到 155a5ad。

---

## 1. 版本映射

### 1.1 平台与提交事实

| 版本 | attempt | 提交时间（CST） | 评分 | 出分状态 | 包目录（提交日志 artifact 数） | 包文件数 / 字节 |
|---|---:|---|---:|---|---|---|
| R1 | 167297 | 2026-12-17 09:29:14 | **78.0** | `scored` / `partial` | 30 个 artifacts；无 `templates/`、`schema/result.schema.json`、`references/{caption_statistics,method_selection,qa_checklist,missing_codes,unit_conversions}` | 30 / 411,441 |
| R2 | 170492 | 2026-12-19 15:34:40 | **71.3333** | `scored` / `partial` | 41 个 artifacts；包含上述全部新增文件 | 41 / 498,634 |

- R1 bundle：`110,023,045 B`，`entries 73`，sha256 `a37dcf007ba212405cc622dfdd873007419e2668b09b6777ec39fa839e1cff5b`（`bohrium/tmp/p2-trace/submit-mda-2026-12-17-v2.log`）。
- R2 bundle：`110,207,821 B`，`entries 95`，sha256 `6e3cb7c2b76b3323ac6366690131294cb5552753f09fb3487c4f4e6223aaf623`（`bohrium/tmp/p2-trace/submit-mda-r2-2026-12-19.log`）。
- 平台记录（`platform-status-167297.json` / `platform-status-170492.json`）：
  - 167297：`createdAt=2026-12-17T01:29:14Z`，`score=78`，`harbor_reward=0.78`，`harbor_status=scored`；`resultsJson` 仍带历史 `evaluation_error` 字段，但 `scoringState.state=final`、`scoreIsFinal=true`。
  - 170492：`createdAt=2026-12-19T07:34:40Z`，`updatedAt=2026-12-19T07:54:39Z`，`score=71.3333`，`harbor_score=71.333333`，`harbor_status=scored`。

### 1.2 git 树与提交时刻

| commit | 提交时间（+0800） | 文件数 / 字节 | 说明 |
|---|---|---:|---|
| `155a5ad` | 2026-12-16 22:10:44 | **30 / 411,441** | P0/P1 修复版，selftest 48/48；**167297 实际提交树** |
| `48e774d` | 2026-12-17 14:31:41 | 30 / 466,699 | round1 跨包修复（mda 的 headerless、SQLite 选表、task focus、sources/别名、图表排除组列等）；**发生在 167297 提交之后** |
| `54111df` | 2026-12-18 11:58:14 | 41 / 489,030 | mda 新增 `schema/result.schema.json`、5 个 templates、5 个 references 文档/表 |
| `278567b` | 2026-12-18 22:24:56 | **41 / 498,634** | raw input snapshot + V8 校验；**170492 实际提交树** |

**提交树核验**：
- `git -C repo-sync ls-tree -r -l <ref> -- p2/mda` 的字节数：155a5ad = 30/411,441，与 `P2-SUBMIT-mda-2026-12-17.md` 记录的包体完全一致；48e774d = 30/466,699。
- R1 提交日志 `bundle_response.metadata.manifest.artifacts` 只有 30 个输出，且不含 `caption_statistics` / `clean_plan.template` / `result.schema`；R2 日志有 41 个输出并含上述文件。
- 当前 `bohrium/p2/mda` 41 个文件与 `278567b` 的归档副本 41/41 SHA256 相同。
- `bohrium/p2/_eval/r1-package-sha256.json`（mtime 2026-12-18 10:16）的 mda 30 条哈希 **30/30 匹配 48e774d**、不匹配 155a5ad。它记录的是“R1 轮收尾代码”，不是 167297 的实际提交快照；这也是任务单把 R1 写成 `48e774d 期` 的来源，特此说明。

### 1.3 可复现的引用与 diff 命令

```powershell
git -C repo-sync ls-tree -r -l 155a5ad -- p2/mda   # 30 files / 411441 bytes
git -C repo-sync ls-tree -r -l 48e774d -- p2/mda   # 30 files / 466699 bytes
git -C repo-sync ls-tree -r -l 278567b -- p2/mda   # 41 files / 498634 bytes
git -C repo-sync diff --numstat 155a5ad 278567b -- p2/mda
git -C repo-sync diff --numstat 48e774d 278567b -- p2/mda
```

对应 diff 已保存：`diff-R1-155a5ad-R2-278567b.patch`、`diff-48e774d-to-278567b.patch`、`diff-numstat*.txt`。

---

## 2. 逐文件 diff 表

下表左两列分别是 `155a5ad→278567b`（实际提交差）与 `48e774d→278567b`（以任务单基线计的差，`—` 表示该基线已包含）。分类按任务单：**代码（行为变化，高） / 代码（行为变化，中/低） / 代码（新增行为） / 文档 / 数据表 / 模板 / 契约 / 测试**。

| 文件 | + / −（155a5ad→R2） | + / −（48e774d→R2） | 性质 | 主要变化与判定 |
|---|---:|---:|---|---|
| `README.md` | 11 / 9 | 5 / 3 | 文档 | 写清 raw snapshot 与自检 55 条；不改运行行为 |
| `SKILL.md` | 23 / 5 | 20 / 5 | 文档 | 增加 `evidence/inputs`、模板/参考文件说明；不改运行行为 |
| `SUBMISSION.md` | 11 / 11 | 3 / 3 | 文档 | 提交说明与包体计数更新 |
| `references/caption_statistics.md` | 41 / 0 | 41 / 0 | 文档（新增） | 图注统计速查；运行时不读取 |
| `references/environment.md` | 2 / 2 | 1 / 1 | 文档 | 环境/产物说明补快照 |
| `references/method_selection.md` | 38 / 0 | 38 / 0 | 文档（新增） | 方法选择速查；运行时不读取 |
| `references/missing_codes.csv` | 20 / 0 | 20 / 0 | 数据表（新增） | 缺失码参考表；运行时不读取 |
| `references/qa_checklist.md` | 43 / 0 | 43 / 0 | 文档（新增） | QA 清单 |
| `references/unit_conversions.csv` | 9 / 0 | 9 / 0 | 数据表（新增） | 单位换算参考表；运行时不读取（脚本内另有 `UNIT_CONVERSIONS` 常量） |
| `schema/result.schema.json` | 191 / 0 | 191 / 0 | 契约（新增，非运行时代码） | 描述 `result.json` 结构；`scripts/*.py` 不读取该文件，未参与本次状态路径 |
| `scripts/mda_case.py` | 216 / 77 | — | 代码（行为变化，高） | 新增任意形状 `datasets/data` 归一、路径递归解析、`data` 字典字符串值、文档文件跳过、契约别名、`sources`；**其中声明数据也被 `is_documentation_file` 跳过（见 4.2 回归）** |
| `scripts/mda_guard.py` | 1 / 0 | 1 / 0 | 代码（行为变化，低） | 仅新增 `input_snapshot_failed: degrading`；其余 26 种 severity 未变 |
| `scripts/mda_io.py` | 368 / 53 | — | 代码（行为变化，高） | 前导说明行/重复表头/合成无表头列名、JSONL、SQLite 表选择评分、`discover_inputs` 文档过滤；改变读入数据路径 |
| `scripts/mda_manifest.py` | 72 / 1 | 72 / 1 | 代码（新增行为） | 新增 `snapshot_inputs()`（复制原始字节、重名 `_1`、双哈希、`matches_source`）；manifest 增加 `input_snapshots[]` 与每条 input 的 `snapshot/snapshot_sha256` |
| `scripts/mda_schema.py` | 299 / 74 | — | 代码（行为变化，高） | 中英同义词/自然语言列名、`focus_columns` 归一化、`_is_group_like_column`、数值编码分组规则、`infer_analysis_plan(task_text=...)`；改变 target/group 选择 |
| `scripts/mda_verify.py` | 31 / 4 | 31 / 4 | 代码（行为变化，中） | **V8 改为必须存在 `input_snapshots` 且逐个重算哈希/`matches_source`**；缺失/错误一律 fail |
| `scripts/mda_viz.py` | 80 / 20 | — | 代码（行为变化，中） | 数值编码组列不画直方图/散点/热图；图表顺序调整；spec 增加 `role`（但 `run_analysis.py:983-987` 未把 `role` 写进最终 `figures[]`，见 2.1 附注） |
| `scripts/run_analysis.py` | 268 / 24 | 50 / 6 | 代码（行为变化，高） | `_pick_main_table` 评分选主表；task focus target/group；图表上限 8→10；`sources/output_files/artifacts/quality_report` 及二次契约解析；S9 快照复制与 `input_snapshot_failed`；V8 失败降 `partial` |
| `templates/clean_plan.template.json` | 34 / 0 | 34 / 0 | 模板（新增） | case/计划示例；运行时不读取 |
| `templates/figure_plan.template.json` | 38 / 0 | 38 / 0 | 模板（新增） | 图表计划示例 |
| `templates/output_contract.template.json` | 15 / 0 | 15 / 0 | 模板（新增） | 契约字段清单示例 |
| `templates/report_template.md` | 65 / 0 | 65 / 0 | 模板（新增） | 9 节报告模板 |
| `templates/stats_plan.template.json` | 34 / 0 | 34 / 0 | 模板（新增） | 统计计划示例 |
| `tests/selftest.py` | 219 / 2 | 36 / 0 | 测试 | 保留全部旧测试，新增 E26–E32；48→55 项，不参与运行时 |

**附注（不改状态的实现不一致）**：`mda_viz.select_charts()` 在每张图 spec 里加了 `role`，`run_analysis.py:983-987` 构造 `figures_rel` 时没有复制 `role`，所以最终 `result.json.figures[]` 里看不到 `role`（实测 normal_iris 10 张图均无 `role`）。这属于 48e774d 新能力未完全落盘，不是降档路径，但重交前值得顺手补一行。

---

## 3. 降档路径全表

### 3.1 状态机与退出码

- `mda_guard.Guard.status()`（`mda_guard.py:114-119`）：有 `blocking` → `blocked`；否则有 `degrading` → `partial`；否则 `ok`。
- `run_analysis.finalize()`（`run_analysis.py:990-992`）：`ctx["status"]` 若已是 `blocked/failed` 则保留；`ledger.violations` 会把 `ok` 降 `partial`。
- V8 自检失败（`run_analysis.py:1168-1179`）：仅当当前为 `ok` 时降 `partial`，并登记 `self_check_failed`（degrading），把失败项写入 `checks/summary/report`。
- 退出码（`run_analysis.py:1288-1293`）：默认只要 `result.json` 写盘成功就 `rc=0`（即使 `partial/blocked`）；`--strict` 且非 `ok` 返回 2；`result.json` 写盘失败或主流程异常返回 1。

### 3.2 `mda_guard.py` 全部 guard 类型（27 种）

| severity | 类型 | 触发点（R2 代码） | 结果 |
|---|---|---|---|
| blocking | `empty_table` | 无数据源/空表/清洗后空（S2、S4） | `blocked` |
| blocking | `encoding_error` | 所有候选编码失败（`mda_io`） | `blocked` |
| blocking | `db_connect_failed` | SQLite 打不开（`mda_io.read_sqlite`） | `blocked` |
| blocking | `permission_denied` | 目录/文件读写失败（`preflight_output`、`write_*`、S2/S4） | `blocked` |
| blocking | `unsupported_format` | 不支持格式（`mda_io`） | `blocked` |
| blocking | `parse_error` | 解析失败（`mda_io`） | `blocked` |
| blocking | `missing_input` | `case.json/task.md` 或声明数据文件缺失（S1） | `blocked` |
| blocking | `serialization_error` | JSON 序列化失败（`mda_guard.write_json`） | `blocked` |
| degrading | `missing_column` | 必需列缺失且无同义列（`detect_missing_columns`） | `partial` |
| degrading | `type_mismatch` | 类型不符比例超阈值 | `partial` |
| degrading | `division_by_zero` | 分母为 0（`safe_div`） | `partial` |
| degrading | `db_query_failed` | SQL 执行失败但可回退/跳过 | `partial` |
| degrading | `impute_impossible` | 无法插补 | `partial` |
| degrading | `row_conservation_violation` | 行数账本不守恒 | `partial` |
| degrading | `unexpected_error` | 未预期异常（各阶段 try/except） | `partial` |
| degrading | `chart_failed` | 单张图渲染失败（S6） | `partial` |
| degrading | `report_placeholder_unresolved` | 报告占位符未解析（S7） | `partial` |
| degrading | `self_check_failed` | `mda_verify` 任一 fail（S8） | `partial` |
| degrading | **`input_snapshot_failed`** | **R2 新增：快照复制/建目录失败（S9）** | **`partial`** |
| degrading | `duplicate_column_name` | 重复列名唯一化 | `partial` |
| informational | `domain_violation` | 领域约束命中（flag） | 不改 |
| informational | `outlier_detected` | 异常值标记 | 不改 |
| informational | `constant_input` | 常量列 | 不改 |
| informational | `contract_absent` | 无 output_contract | 不改 |
| informational | `preamble_skipped` | 跳前导说明行 | 不改 |
| informational | `encoding_fallback` | 编码回退成功 | 不改 |
| informational | `derived_group` | 派生分组 | 不改 |

只有 `input_snapshot_failed` 是 R2 新增类型；R1→R2 的 `mda_guard.py` diff 只有这一行，guard 调用点数量 37→39（`run_analysis` 新增 2 处，其他不变）。因此 **R2 没有新增其他异常严重级别**；其余降档风险只能来自旧路径被新输入解析/选择逻辑更频繁触发。

### 3.3 快照路径逐步核对

- `run_analysis.py:950-967`：`snapshot_paths = input_paths` 加 `input_dir/case.json`、`input_dir/task.md`（存在才加）；调用 `mda_manifest.snapshot_inputs()`；异常被 `except Exception` 捕获成 `snapshots=[]` 并登记 `input_snapshot_failed`；逐条 error 再登记同一类型。
- `mda_manifest.py:55-104`：`snapshot_inputs()` 建 `output/evidence/inputs/`，复制原始字节；异常（`OSError`/`FileExistsError`）变成记录里的 `error`；正常时写 `source/snapshot/original_name/bytes/sha256/source_sha256/matches_source`。文件名冲突加 `_1` 后缀。
- `run_analysis.py:1056-1062`：`raw_snapshot = {dir, n_files, all_match_source, files}`；`1086-1087` 写 `input.snapshots` 与 `evidence.input_snapshots/raw_snapshot_dir`；`manifest` 在 `1153-1160`、`1223-1230` 两次重建，`manifest_input_paths = snapshot_paths`（含 case/task）。
- `mda_verify.py:430-465`：V8 读取 `manifest.input_snapshots`，逐条检查文件存在、可读、sha256 等于记录值、`matches_source` 为真；最终判据是  
  `ok_v8 = bool(inputs) and not no_hash and bool(snaps) and not bad_snaps`  
  任一不满足即 V8 fail → `verification.ok=False` → `self_check_failed`（degrading）→ `ok` 降 `partial`。
- **关键发现**：`bool(snaps)` 与 `bad_snaps` 把“快照没产出来/没核成”和“快照与源不一致”合并成同一个 hard fail，没有 `unknown/soft` 分支；这正是任务单第 5 问所指的模式。

### 3.4 任务单五个必答问题

#### 1) `/input` 不可读、`case.json` 缺字段、`task.md` 不存在 ⇒ 会怎样？

| 场景（探针夹具） | R1 结果 | R2 结果 | 说明 |
|---|---|---|---|
| 输入目录不存在（`missing_input`） | `blocked`，verify fail（V1 缺 cleaned.csv），5 条异常 | `blocked`，verify fail（V1），5 条异常 | `missing_input`（blocking）+ `empty_table`（blocking）；R2 快照为 0 文件无额外影响 |
| 缺 `case.json`（`missing_case_json`） | `blocked`，verify ok，3 条异常 | `blocked`，verify ok，3 条异常 | 仍自动发现 iris.csv 并产出 150 行分析，但 `missing_input`（blocking）使状态保持 blocked |
| 缺 `task.md`（`missing_task_md`） | `blocked`，verify ok，1 条异常 | `blocked`，verify ok，1 条异常 | 同上；R2 快照只剩 2 个文件（不因为少一个文件而降 V8） |
| 声明数据文件缺失（`missing_dataset`） | `blocked`，verify fail（V1），3 条异常 | `blocked`，verify fail（V1），3 条异常 | `missing_input` + `empty_table`；快照仍复制 case/task 两个文件 |
| 数据路径存在但是目录（`dataset_is_dir`） | `blocked`，verify fail（V1），3 条异常 | `blocked`，verify fail（V1），4 条异常 | `permission_denied` blocking；R2 额外多一条 `input_snapshot_failed`（source not found），状态不改变 |
| 只读输入文件（`readonly_input`） | `ok`，verify 8/8 | `ok`，verify 8/8，3 快照全匹配 | 只读不影响复制；源文件未被修改 |
| 软链数据文件（`symlink_input`） | `ok` | `ok`，4 个快照全匹配 | R2 同时复制真实文件与软链名下的字节，均 `matches_source=true` |

**结论**：`/input` 不可读、缺 `case.json`/`task.md`/数据文件时，R1/R2 都是 `blocked`，默认 `rc=0`，`--strict` 返回 2；这类降档是既有逻辑，不是 R2 引入。OS 级 ACL 拒绝（读权限被剥夺）本轮**未验证**，只验证了“路径不存在 / 目录冒充文件 / 只读文件”。

#### 2) 快照哈希与源不一致 ⇒ 会怎样？是否 hard、是否降 status？

- **复制阶段不一致**（如源在复制/哈希之间变化）：`mda_manifest.py:100` 写 `matches_source=false`；`run_analysis.py:963-967` 记 `input_snapshot_failed`（degrading）；V8 的 `bad_snaps` 又判 fail → `self_check_failed` → 原 `ok` 降 `partial`；默认 `rc=0`，`--strict` rc=2。
- **复制后快照被改**（`probes/tamper_snapshot_probe.py`）：R2 结果 `status=partial`、`verify.ok=false`、`n_fail=1`、失败项 `V8 证据清单`；单独跑 `mda_verify.py --output ... --json` 返回 `rc=1`、`ok=false`、`failed_checks=['V8 证据清单']`。
- **复制后源文件被改**（`probes/source_change_probe.py`）：**V8 抓不到**。实测 `status=ok`、`verify.ok=true`、`n_fail=0`，但 schema 里 `manifest.inputs[0].sha256`（源现哈希 `b07ff…`）与 `snapshot_sha256`（旧哈希 `09d17…`）已经不同，`raw_snapshot.all_match_source` 仍为 `true`。原因是 V8 只重算“快照文件 vs 记录里的快照哈希”，并信任复制时写下的 `matches_source` 布尔值；它不重读源，也不比较 `manifest.inputs[].sha256` 与 `snapshot_sha256`。这是完整性缺口，不会造成降档（反而是假绿）；若重交建议补一条交叉核对。
- **V8 是否 hard**：是，`add("V8 证据清单", False, ...)` 属于 `checks` 的 fail，直接使 `verification.ok=false` 并登记 degrading 的 `self_check_failed`；不是 `unknown/soft`。

#### 3) 超大文件 / 只读挂载 / 软链 ⇒ 快照写失败时怎么办？

- **只读输入**：实测 R1/R2 均 `ok`；`shutil.copyfile` 读取源文件并写入可写 output，不受源只读位影响。
- **软链**：实测 R1/R2 均 `ok`；R2 把软链指向的内容按软链文件名复制进 `evidence/inputs/`，`matches_source=true`；同时自动发现的真实文件也被复制（`iris.csv`、`iris_link.csv` 两份）。不会因软链失败。
- **超大文件**：
  - 32 MB 单文件直接调用 `snapshot_inputs()`：`0.1179s`，复制后 SHA256 与源一致（`source_bytes=33,554,432`）。
  - 5,000 行完整案例：R1 2.96s / R2 3.10s，均 `ok`，快照 3 个全匹配。
  - 100,000 行合成案例（约 1.9 MB）：R1 在 600s 内未跑完（分析阶段本身，非快照），该夹具已剔除；官方最大案例为 Concrete 1,030 行，此路径**未验证**。输出会额外占用与输入数据等量的磁盘空间，平台外部输出大小上限**未验证**。
- **只读挂载**：本机无法制造真正只读挂载（**未验证**）；只读文件与只读输入目录在 Windows 下可读可复制。Linux 只读挂载若允许读，`snapshot_inputs` 只写 output，应不受影响，但未实测。
- **快照写失败**（用 `out/evidence/inputs` 预先放一个普通文件模拟目录不可建）：R2 不崩溃，`snapshot_inputs` 捕获 `FileExistsError` 返回 3 条 error 记录；`guard` 记 3 条 `input_snapshot_failed`；V8 fail + `self_check_failed`；`status=partial`，`verify.ok=false`，结果仍写盘，`rc=0`。R1 无快照逻辑，同夹具 `status=ok`、verify 8/8、`rc=0`。这是实测到的唯一一条“正常输入下 R2 比 R1 低”的状态路径，但它需要 output 预先存在同名阻塞物/磁盘/权限问题；正常新建输出目录不会出现。

#### 4) 写快照是否吃预算（64 请求 / 900 秒）？

- **模型请求**：快照是纯本地文件 I/O，不调用模型/网络，**新增模型请求为 0**；64 请求预算不受影响。
- **耗时（Concrete 1030 最大官方量级案例，各测 3 次，`--no-png`）**：
  - R1：`[2.770, 2.755, 2.716]s`，median **2.755s**；
  - R2：`[3.223, 3.259, 3.247]s`，median **3.247s**；
  - 差 **+0.492s（+17.9%）**。该差值包含快照复制、R2 多出的 2 张图、二次契约解析与更多结果字段，未做逐项拆分；整体耗时远低于 900s。
- 32MB 快照复制单独 `0.118s`（约 270MB/s），拷贝成本随输入大小线性增长；对比官方 3 案例（Iris 4.6KB、Wine 11KB/24KB、Concrete 61KB）可忽略。若隐藏输入是数百 MB，复制时间与输出体积才会成为问题（**未验证**）。

#### 5) 有没有“未核/缺失”被当成“失败”？

**有，且只有 V8 这一条新增路径**（其余 V7 无图时是 `skip`，不是 fail）：

- `mda_verify.py:459` 的 `bool(snaps) and not bad_snaps` 把“快照列表为空/快照目录没建成/快照不可读”与“快照存在但哈希不一致”都判 V8 fail。
- `mda_guard.py:45` 把 `input_snapshot_failed` 定为 degrading，叠加 `self_check_failed` 后，任何快照写失败都会把原本 `ok` 的分析降成 `partial`（实测 `snapshot_dir_collision`：R1 ok / R2 partial）。
- 这与之前在 ppt/ppt2/p2ppt 修的“未核 ≠ 失败”同类：环境/路径问题导致快照没产出时，核心分析产物仍是正确的，但 status 被拉低。区别在于题面把“原始快照”列为交付要求，所以“未产出快照”是否应完全 soft 需要 lead 定；但至少应把“无法核/未尝试”与“快照内容与源不一致”分开记录，而不是统一 hard fail。
- **其他“未核”**：V8 对复制后源变化不重读（见上），属于“该核未核却报 pass”（假绿），方向相反，也应一并补。

---

## 4. 本地 before/after 复现

### 4.1 复跑方法与总表

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe bohrium\tmp\mda-regression-2026-12-19\probes\run_probes.py `
  --out bohrium\tmp\mda-regression-2026-12-19\probe-results.json
```

每次均用 `--no-png`，输入为 `fixtures/probes/<case>/input`，输出/工作目录在 `runs/probes/<case>-<R1|R2>/`；原始日志同目录 `*.log`。总表（`probe-results.json`）：

| 夹具 | R1 status / verify / 失败项 | R2 status / verify / 失败项 | 备注 |
|---|---|---|---|
| `normal_iris`（有表头 CSV） | ok / true / — | ok / true / — | 150 行；stats/cleaned 哈希相同；R2 figs 10 vs R1 8 |
| `normal_wine`（SQLite+CSV） | ok / true / — | ok / true / — | 178 行；target=alcohol，group=class；stats/cleaned 相同 |
| `normal_concrete` | ok / true / — | ok / true / — | 1030 行；AOV F/η² 相同；2 条 informational 相同 |
| `headerless_iris`（官方 `bezdekIris.data`） | **partial** / false / `V4 正文与登记一致` | **ok** / true / — | R2 修复无表头 150 行；R1 149 行且 V4 fail |
| `declared_docname`（声明 `task_data.csv`） | **ok** / true / — | **blocked** / false / `V1 产物齐全` | **R2 回归**：`mda_case.py:186` 跳过声明数据 → empty_table blocking |
| `snapshot_dir_collision`（output/evidence/inputs 预先为文件） | **ok** / true / — | **partial** / false / `V8 证据清单` | **R2 回归**：`input_snapshot_failed`×3 + `self_check_failed` |
| `missing_input` | blocked / false / V1 | blocked / false / V1 | 5 条异常相同 |
| `missing_case_json` | blocked / true / — | blocked / true / — | 3 条异常相同；R2 2 个快照 |
| `missing_task_md` | blocked / true / — | blocked / true / — | 1 条异常相同；R2 2 个快照 |
| `missing_dataset` | blocked / false / V1 | blocked / false / V1 | 3 条异常相同 |
| `dataset_is_dir` | blocked / false / V1 | blocked / false / V1 | R2 多 1 条 `input_snapshot_failed`（degrading） |
| `readonly_input` | ok / true / — | ok / true / — | R2 3 快照匹配 |
| `symlink_input` | ok / true / — | ok / true / — | R2 4 快照匹配 |
| `constant_column` | ok / true / — | ok / true / — | 常量列未触发图表失败 |
| `large_5k` | ok / true / — | ok / true / — | 5000 行；约 3.0s |
| `snapshot_tamper_R2` | — | **partial** / false / `V8 证据清单` | 复制后篡改快照；`rc=0` |
| `direct_verify_tamper` | — | verify false，**rc=1** | 直接跑 `mda_verify.py --json` |
| `source_change_R2` | — | **ok** / true / — | 复制后改源文件，V8 假绿（漏洞） |

核心相同性证据（normal_*）：
- `statistics` JSON 排序后 SHA256：iris `49d756eb30d561d6…`、wine `189d90c4603cb2eb…`、concrete `591ce48f9a0525d0…`，R1/R2 完全一致。
- `results/cleaned.csv` SHA256：iris `09d1766be79ec606…`、wine `e6b34e374b3078d0…`、concrete `45d538e3da6de25b…`，R1/R2 完全一致。
- 三者 `summary`、`row_counts`、`rules` 也完全相同；R2 仅新增 `sources/raw_snapshot/output_files/quality_report` 等字段与 2 张图。

### 4.2 原始片段（rc / status / failed_hard / anomalies）

**A. `declared_docname`：R2 把显式声明的数据文件当说明文件跳过（新增回归）**

```text
[R1] declared_docname: rc=0 status=ok verify=True  rows=150
[R2] declared_docname: rc=0 status=blocked verify=False fail=['V1 产物齐全']
  异常：
  - informational/informational: 跳过说明/元数据类文件（不作为数据表）: task_data.csv
  - empty_table/blocking: 没有任何数据源可用，无法进入分析阶段（不生成编造数据）
  - self_check_failed/degrading: 回算自检未全部通过：V1 产物齐全
```

对应代码：`mda_case.py:182-189` 在 `_extract_datasets` 中对**已声明路径**也调用 `mda_io.is_documentation_file(cand)` 并 `continue`。`is_documentation_file` 把文件名分词后只要任意 token ∈ `{task, notes, meta, schema, ...}` 即判为说明文件，所以 `task_data.csv` 被跳过。`mda_io.py:36` 注释写“显式声明的路径仍按声明读取”，与调用方行为不一致。

**B. `snapshot_dir_collision`：快照不可写时 R2 降 partial，R1 仍 ok**

```text
[R1] snapshot_dir_collision: rc=0 status=ok      verify=True  n_fail=0  failed=[]
[R2] snapshot_dir_collision: rc=0 status=partial verify=False n_fail=1  failed=['V8 证据清单']
  异常：input_snapshot_failed (degrading) ×3 + self_check_failed (degrading)
  V8 detail: "inputs 为空或缺哈希: []；快照 3 个，问题:
             [{'snapshot': None, 'why': 'missing_or_error',
               'error': 'FileExistsError: ... evidence\\inputs'}]"
```

**C. 快照篡改 / 源变化**

```text
snapshot_tamper_R2: rc=0 status=partial verify_ok=false n_fail=1 failed_checks=['V8 证据清单']
direct_verify_tamper: rc=1 okay=false failed_checks=['V8 证据清单']
source_change_probe: source_changed_after_copy=true; status=ok verify_ok=true n_fail=0
  manifest.inputs[0].sha256        = b07ff689...   （源现哈希）
  manifest.inputs[0].snapshot_sha256 = 09d1766b... （旧快照哈希）
  raw_snapshot.all_match_source = true
```

**D. 缺失输入（R1/R2 同）**

```text
missing_input: rc=0 status=blocked verify_ok=false failed=['V1 产物齐全']
  anomalies: missing_input(blocking), informational, contract_absent, empty_table(blocking), self_check_failed
missing_task_md: rc=0 status=blocked verify_ok=true  rows=150; anomalies=[missing_input(blocking)]
```

### 4.3 自检

- R1 副本：`tests/selftest.py` **48/48，rc=0**，耗时 23.8s，包体 D1–D4 通过（30 文件 / 401.8 KB）。
- R2 副本：`tests/selftest.py` **55/55，rc=0**，耗时 27.3s，包体 D1–D4 通过（41 文件 / 486.9 KB）。
- 日志：`selftest-R1.log`、`selftest-R2.log`。

---

## 5. 结论与建议

### 5.1 这 20 分是不是 R2 某处改动拉低的？

**结论：没有找到可验证的因果机制；现有证据不能把 −6.67 归因到 R2。** 依据如下：

1. **核心数值没有变**：题面披露的三类 UCI 同结构案例（Iris/Wine/Concrete）上，R1/R2 `status=ok`、verify 全过，`statistics`、`cleaned.csv` 哈希逐个相同；R2 的差异是新增 2 张图、raw snapshot、更多证据字段。若隐藏案例就是这三类数据，R2 没有“把数值算错/把状态拉低”的路径。
2. **两条实测 R1→R2 回归都只在边界触发**：
   - `task_data.csv` 类文档词文件名：官方题面只写 UCI 数据，未给出真实文件名（**未验证**）；UCI 原始文件 `bezdekIris.data`/`wine.data`/`concrete_data.csv` 均不触发。
   - `evidence/inputs` 目录被同名文件占用：正常沙箱新建 `/app/output` 不会触发；平台运行时是否存在旧输出/只读输出/磁盘限制未知（**未验证**）。
3. **平台侧可见信息不足**：尝试 170492 的 scoring log 被拒（`playground attempt logs 170492` rc=3，“server grants it to the challenge owner…”），没有分案例 score；`resultsJson/scoringDetails` 只有总分与同一句 summary。无法判断 3 案分别几分，也无法知道是否某案发生 `blocked/partial`。
4. **历史同包波动量级更大**：`P2-BATTLEPLAN-2026-12-13.md` 记录一期同包重交 60→76→65→70→82；本轮 78→71.33 的差（−6.67）完全落在该波动量级内。不能证明这次就是方差，但也不能排除。

因此：**若必须三选一，选 3（不动）**；不整包回滚、不原样重交。若 lead 要把剩余额度再交一次，则选 2 的局部修正（见下），但收益是边界稳健性，不是已被证明的分数上涨。

### 5.2 三选一的代价

| 选项 | 做法 | 代价/风险 | 结论 |
|---|---|---|---|
| 1. 整包回滚到 78 分版 | 回到 `155a5ad`（30 文件） | 丢掉 `48e774d` 所有修复（无表头 `.data`、SQLite 选表、task focus、`sources/datasets` 契约字段、图表排除组列），丢掉 5 个 templates/schema/references，丢掉 raw snapshot（题面明写“原始快照”）；自检 55→48；实测 headerless Iris 从 ok 退回 partial（V4 fail）。只能拿回一个 78 的历史分数，但下一次出分仍是方差 | **不建议** |
| 2. 局部回滚/修正，保留其余 | 保留 raw snapshot、templates、UCI 修复；只改 3 处（见 5.3） | 需改代码并重跑 55+ 自检，再次提交消耗 1 次额度；修正只在边界失败路径生效，正常三案例与 170492 输出等价，**不能保证分数超过 78** | **仅在决定再交时采用** |
| 3. 不动（方差/查不出机制） | 保持当前包与 78 最佳成绩；不耗 mda 剩余 2 次额度 | 保留现有不确定性与两个已定位但没有证据表明命中的边界缺陷；若 170492 真的是方差，后续再交可能更高，也可能更低 | **本轮推荐** |

### 5.3 若重交：逐条改哪里、怎么改、为什么不会再有副作用

> 以下是建议，**本轮未改包**；需 lead 批准后另开一轮实现并补自检。

1. **修 `task_data.csv` 被跳过（恢复 R1 行为）**
   - 位置：`scripts/mda_case.py` 的 `_extract_datasets()`，`L182-189`；以及 `mda_io.is_documentation_file()` 规则。
   - 改法：对 `e` 来自 `case.json` 显式声明的路径，不再用 `is_documentation_file()` 跳过；只有目录自动发现（`discover_inputs`）或 `meta_names`（`case.json/task.md`）跳过。若担心声明了真正的 readme，可在记录里标 `declared_doc_name=True` 但不阻断读取，或只在“扩展名非数据扩展”时跳过。
   - 为什么无副作用：`readme/notes/task/...` 的自动发现仍由 `mda_io.discover_inputs()` 过滤；正常 UCI 文件名不含文档 token，路径不变；只把 R1 本来能读的被声明数据恢复回来。
   - 回归：新增 `declared_docname` 用例（R1/R2 对照），并保留现有 `E29`（readme/notes 跳过）。预期 `status=ok`、150 行、verify 通过。

2. **把“快照未产出/未核”与“快照哈希不一致”分开（对齐 P5/P6/P7 语义）**
   - 位置：`scripts/mda_manifest.py:55-104`、`scripts/mda_guard.py:45`、`scripts/mda_verify.py:430-465`、`scripts/run_analysis.py:950-967`。
   - 改法：`snapshot_inputs()` 区分“目录/权限不可用（没有产生快照记录）”与“已复制但哈希/源不符（真实失败）”；对前者在 result 根层写 `raw_snapshot.verification="not_verified"` / `note="快照未核（soft）"`，guard 用 informational/soft 或单独 `input_snapshot_unavailable`，不要直接 degrading；`mda_verify` V8 在快照列表为空/全部 error 时返回 `skip/unknown`（不参与 `verify.ok=false`），只有“快照文件存在但 sha 与记录不符”或“manifest 声称 matches_source 而实际不成立”才 fail。若担心文档要求“快照必须存在”，可保留“缺快照”在 `result.uncertainty` 明示，但不把整份分析降 `partial`。
   - 为什么无副作用：正常案例仍走 pass 分支；真篡改仍 hard fail（实测需保留 `snapshot_tamper` 回归）；只改变“环境根本无法写快照”的 status 语义，避免 fake partial。
   - 回归：把现有 `snapshot_dir_collision` 期望从 `partial` 改为 `ok + raw_snapshot.verification=not_verified`；保留 `snapshot_tamper` 期望 `partial + V8 fail`；同步 README/SKILL 自检计数。

3. **补两个小洞（可选但建议）**
   - `run_analysis.py:983-987` 构造 `figures_rel` 时补 `"role": ch.get("role")`，让 `mda_viz` 已写入的图表角色真正进入 `result.json`（normal_iris 当前 10 张图 role 均为 None）；不改任何数值/状态，仅让“图表选型”证据可被评审读取。
   - `mda_verify` V8 增加一项交叉核对：`manifest.inputs[].sha256 == snapshot_sha256`（或对可读源重算）；只在源/快照真正不一致时 fail，关闭 `source_change_probe` 的假绿。无正常路径副作用。

### 5.4 如果重交，这一版比 170492 强在哪、且为什么是“可被评分”的强

必须诚实分开说：

- **在已知三类 UCI 正常路径上：没有可测的分数增强**。R1/R2 的 `statistics`、`cleaned.csv` 已逐字节相同；R2 本来就有 headerless 修复、raw snapshot、templates/schema；上述 3 处修正不会改变这三个正常案例的数值与状态（`normal_*` 仍 ok）。因此不能宣称“重交必涨”或“比 170492 强 6 分”。
- **可被评分的强点只在具体失败模式**：
  1. 若隐藏案例用 `task_data.csv` 之类含文档 token 的显式数据文件名，170492 会 `blocked`（任务完成度/结果完整性直接受损），修正版能正常产出 150 行 `ok` 结果；
  2. 若评测环境的 `evidence/inputs` 预存在/不可写，170492 会把正确分析降 `partial`，修正版保持 `ok` 并在根层如实标“快照未核（soft）”；
  3. 若评审读取 `result.json.figures[].role` 或核对 `manifest.inputs[].sha256` 与 `snapshot_sha256`，修正版能给出 170492 缺失的字段/一致性；
  4. 这些变化都发生在**平台会实际运行的脚本输出**（状态/结果字段/自检），不是只改文档或自检计数，因此属于可被机器/评审观察的强。
- **但“隐藏三案例是否命中这些模式”未验证**；在现有证据下，它更适合作为“避免下一次边界事故”的补丁，而不是“解释 −6.67”的修复。若只剩 2 次额度且榜单只取历史最高 78，原样重交的期望收益近似彩票；建议要么不动，要么按 5.3 改完再交一次并明确接受仍可能低于 78。

---

## 6. 未验证清单

| 项 | 状态 | 说明 |
|---|---|---|
| 官方固定 3 案例的真实 `case.json/task.md`/文件名/字段 | **未验证** | 仓库只有题面与自造 UCI 夹具；本报告用题面披露的 UCI 数据构造同结构夹具，不能保证官方文件形状 |
| 170492 分案例分数 / hidden verifier 日志 | **未验证** | 平台 attempt logs 仅题主可读（rc=3）；`resultsJson` 只有总分 71.333333 |
| OS ACL 级“/input 不可读” | **未验证** | 只测了不可读路径不存在、目录冒充文件、只读文件；未在 Linux 权限/挂载命名空间下测 |
| 真正只读挂载 | **未验证** | 本机 Windows 无 mount 权限；只读文件可复制 |
| 100k 行完整分析耗时 | **未验证** | R1 在 600s 内未完成，夹具已剔除；只测了 5k 行完整链路和 32MB 单文件复制 |
| 平台对 `/app/output` 的大小上限 / 预存状态 | **未验证** | 若平台限制输出体积或复用已有 output 目录，快照复制/目录碰撞的风险需另测 |
| Linux 下 `os.path.samefile` / 权限异常文案差异 | **未验证** | 复制逻辑跨平台应成立，但只在 Windows 实跑；Linux 上 `FileExistsError`/权限文案会不同 |

---

## 7. 证据索引（均位于 `bohrium/tmp/mda-regression-2026-12-19/`）

- 版本与 diff：`version-map.txt`、`commits-between-R1-and-R2.txt`、`diff-R1-155a5ad-R2-278567b.patch`、`diff-numstat.txt`、`diff-48e774d-to-278567b.patch`、`diff-numstat-48e774d-to-278567b.txt`、`diff-48e774d.patch`、`diff-54111df.patch`、`diff-278567b.patch`。
- 副本：`ref-155a5ad/p2/mda/`、`ref-278567b/p2/mda/`。
- 探针：`probes/run_probes.py`、`probes/tamper_snapshot_probe.py`、`probes/source_change_probe.py`；汇总 `probe-results.json`；夹具 `fixtures/`；原始输出与日志 `runs/`。
- 自检：`selftest-R1.log`（48/48）、`selftest-R2.log`（55/55）。
- 包未动证明：`mda-local-md5-before.txt`、`mda-local-md5-after.txt`（清单文件 SHA256 均为 `BAA49A…`）。
- 平台只读记录：`platform-status-167297.json`、`platform-status-170492.json`；`attempt-logs-170492.err`（权限拒绝）。
