# 只读取证报告 · `agent-6aefb2fd`「多步数据分析 Agent」（2026-12-21）

**角色**：只读取证分析员（`forensics-mda`，派自 lead / tree `tree-b74b46fa90c28b34`）
**范围**：只读本地文件 + 在本机 temp 工作目录重跑自检/探针；**未改 `bohrium\p2\mda` 或任何交付包，未联网，未调平台 API，未提交**。
**唯一写入**：本文件（外加 `bohrium\tmp\forensics-mda-2026-12-21\` 下的自检工作目录与两个只写 tmp 的 PNG 探针）。
**包体未动证明**：自检前后 `bohrium\p2\mda` 均为 **41 个文件 / 515,447 B**，`__pycache__` 0 个；最新 mtime 仍为 `2026-12-19 21:00:52 tests\selftest.py`。

---

## 0. 结论摘要（先看这 8 行）

1. **现包就是 83 分那一版**：`bohrium\p2\mda` = 41 文件 / 515,447 B；`171103` 回执 `bundle_bytes=110241447` 与 `mda-FIX-2026-12-19.md:48` 的 dry-run 读数一致，回执 `used=4, refused=false, limit=5`。
2. **−6.67 与 +11.67 都找不到可验证的因果机制**。`171103` 相对 `170492` 的代码改动只在边界路径生效；正常 UCI 三案的核心产物逐字节同（`mda-FIX-2026-12-19.md:74`）。正常路径上**唯一**可见的差异是 4 类小字段（§3.3）。⇒ 主因判断为**判分方差**（置信度：中），不是那三处改动（置信度：高——它们只在边界触发）。
3. **本报告新挖到一条"题面点名 + 本机复现 + 被静默吞掉"的缺口**：**每张箱线图的 PNG 预览永远渲染失败**（`mda_viz.py:589` 用了 matplotlib ≥3.9 已移除的 `labels=` 参数），且失败原因被 `run_analysis.py:1033-1038` 的 `figures_rel` 丢掉、V7 只要求"至少 SVG"而照样 pass。三案都有箱线图 ⇒ **每个案例、每次运行都缺 3 张 PNG 预览**（10 SVG / 7 PNG）。见 §5 候选 **C1**（首选）。
4. 题面 Runtime contract 原句：`Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection`（`_inputs\agent-6aefb2fd\task.md:96`）。这是**题面自己写的预览硬要求**，不是我们发明的加分项。
5. 次选是**命令可执行性保险**（C2：`python`→`python3`/`python` 双写 + 明示 Skill 根目录 `/skills/weekly-skill`）与**一处过期文档计数**（C3：`references\environment.md:31` 写"当前 30 个文件、约 456 KB"，实为 41 / 503.4 KB）。
6. "冲 84–85 改动量最大"的两条：**C4** 增 `examples/demo_output/` 真实示例输出（对标 81.33 的 `162508`）与 **C5** 纯标准库 PNG 光栅器（无 matplotlib 也保证 10/10 预览，是本机能证明的最大鲁棒性缺口）。两条的"题面依据"都成立，但**平台是否真给分，证据强度低于 C1**。
7. 榜面：mda 的 `Solid` 档上限 12-16 时为 81.33、全站 289 个 Solid 样本、0 个 Strong（`BAND-LAW-2026-12-16.md:35,73`）；现在全站最高 84、我们 83 第 2（`NEXT-TASK.md:24,44,340`；`ledger.json:56-69`）。⇒ 这一笔的现实目标写作 **84（+1）**；85 是 `Solid→Strong` 的刀口，全站至今无人到过（除 G04）。
8. `170492` 里"本地更强但平台不会给分"的主要是**静态契约件**（templates / schema / references：运行时不被任何脚本读取）与**自检项数 48→55**；`raw snapshot` 虽然改了运行产物（题面也点名），但平台分并未因此上去。

---

## 1. 题面与评分口径

### 1.1 来源文件

| 文件 | 说明 |
|---|---|
| `bohrium\p2\_inputs\agent-6aefb2fd\task.md` | 题面全文（107 行）；与 `bohrium\status\content-agent-6aefb2fd.md` 同文；`bohrium\probe\agent-6aefb2fd\content.md` 同文 |
| `bohrium\p2\_inputs\agent-6aefb2fd\challenge.json` | 平台块：`title`、`scoring{backend:harbor, strategy:harbor_external_verifier, contract_status:unknown, expected_artifacts:null}`（`:58-71`） |
| `bohrium\status\probe\…` → 实为 `bohrium\probe\agent-6aefb2fd\probe.md` | 开箱探测：题面骨架、预算原句、rubric 引用、"judge 读的就是它"（`:26-42`） |
| `bohrium\status\BAND-LAW-2026-12-16.md` | 成文律：分档文案是分数的函数；`final=(a+b+c)/3`，a/b/c 为整数（`:9-23`） |
| `bohrium\status\SCORING-RESEARCH-2026-12-15.md` | reward×trace 门、隐藏 verifier、三整数平均（`:10-110, 148-178`） |
| `bohrium\status\mda-REGRESSION-2026-12-19.md` / `AUDIT-mda-2026-12-16.md` | 历史取证；本报告只在其上增量 |

### 1.2 逐维表（照抄题面 `task.md:40-46`，原题 100 分 + GitHub 附加 5 分）

| 维度（权重） | 评分点（分值） | 考察内容（题面原文摘要） |
|---|---|---|
| **实际效果 40** | 任务完成度 15；结果正确性 15；结果完整性 5；结果可核验性 5 | 导入、清洗、分析、可视化、报告五段是否在同一环境真的串通；数值/统计口径/图形是否算对、规则与执行是否一致；题目要求的字段、检查点与产物是否覆盖；证据链是否完整到可以重跑 |
| **使用增益 25** | 质量增益 15；效率增益 5；增益可验证性 5 | 相同输入、相同工具权限下加载作品后相对基础 Agent 的分析质量是否**稳定**提升；是否减少人工改代码/补字段/重跑；是否用**公平对照**证明改善 |
| **创新增益 15** | 新增能力 5；方法改进 5；创新证据 5 | 是否形成基础 Agent 不具备或难以稳定实现的能力；步骤编排/检查点/失败回退是否带来实质改进；是否证明创新点的边界与价值 |
| **可靠体验 10** | 调用与易用性 3；运行稳定性 4；异常处理 3 | Agent 能否正确触发和调用、用户能否照说明跑完整链；不同数据形态/规模/重复运行下能否持续产出；对空表、列缺失、类型不符、除零、编码错误、数据库连接失败、权限不足的识别与处置 |
| **生态贡献 10** | 文档完整性 3；资源可复用性 4；分享推广价值 3 | 使用说明、字段字典、环境依赖、示例、边界与维护信息是否齐全；脚本、题集、样例数据、字段字典、评分表能否被他人直接部署复跑；是否沉淀可迁移流程与真实应用价值 |
| **GitHub 链接（附加 5）** | 5 | 评审无需登录即可打开并找到本次提交的作品，得 5 分；缺交或无效得 0（`task.md:50`） |

补充口径（同文）：
- `各评分项只计一次；本节只展示评分维度、分值和考察内容，不展示内部详细分档。`（`task.md:38`）
- `质量与增益以平台固定案例、基础 Agent/Skill Agent 对照结果和可核验记录为依据；文字自述不能替代实际运行证据。`（`task.md:48`）
- 案例已由组织方修题：`complete attributed UCI Concrete(1030), Iris(150, explicit bezdek source variant), Wine(178) snapshots and actual SQLite databases. Original task/16rubric unchanged`（`task.md:107`）⇒ "16 rubric" = 上表 16 个评分点（4+3+3+3+3）。

### 1.3 平台**实际**怎么判（只读证据能证到的部分）

1. **外部隐藏 verifier**：`challenge.json:58-71` → `backend: harbor`、`strategy: harbor_external_verifier`、`contract_status: unknown`、`expected_artifacts: null`、`formula_summary: Scored by the external Harbor verifier. …follow the challenge statement for what to submit.`
   - 文档原句（转引 `SCORING-RESEARCH-2026-12-15.md:39-41`）：平台既不运行也不看这个 grader；`expected_artifacts:null` ⇒ **题面就是唯一契约**（`:44-46`）。
   - 隐藏评分器形态（`:48-58`）：`tests/test.sh` 写 `/logs/verifier/reward.json`；`arm get` 只返回 `README.md + task.json`，取不到 `tests/`（`:60-77`）。
2. **分数 = 三案例各打一个整数再平均**：`BAND-LAW-2026-12-16.md:22-23`（"评分器给三个固定案例各打一个整数分再取平均 … `final=(a+b+c)/3`"）；四题 200 条的小数部分只有 0/1⁄3/2⁄3（`SCORING-RESEARCH-2026-12-15.md:83-87`）。⇒ 我们四笔换算：`68.3333=205/3`、`78=234/3`、`71.3333=214/3`、`83=249/3`。
3. **分档文案只是分数的函数**（不是 rubric 明细）：`did not find`=5；`Partial credit` 34.67–59.67；`Solid` 60.00–84.5；`Strong` 85–100（`BAND-LAW-2026-12-16.md:9-20`）。
4. **trace 门对所有人满分**：`trace_factor: 1.0`、`trace_score: null`、`harbor_errors: 0`（`SCORING-RESEARCH-2026-12-15.md:148-157`；本次 `mda-top50.json` 前 8 条 `scorecard` 全是 `{"harbor_replay_executed":1,"trace_score":null,...}`）。**分差全部来自 reward**。
5. **本机抓不到的东西**：分案例分数、rubric 分项分、隐藏 `tests/test.sh`、别人的包（`SCORING-RESEARCH-2026-12-15.md:116-133`）。`mda-top50.json` 里的 `scorecard` 只有 `harbor_score/harbor_reward/harbor_replay_executed/trace_score` 四个键——**没有维度分**。

### 1.4 硬门 / 软门分层

| 层 | 门 | 出处 |
|---|---|---|
| 提交侧硬门（平台预检） | ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总 ≤2MB、无符号链接；提交包只收文本类（pdf/docx/pptx 等按不合法处理）；提交材料不得含凭证/API Key | `task.md:89,98`；实测数值 `AUDIT-mda-2026-12-16.md:19-20` |
| 提交侧硬禁令 | `Do not submit prepared answers or formal test outputs.`（示例输出≠正式答案，但必须显式标"示例"） | `task.md:94`；交付要求"示意输出须标明为示例，不冒充正式案例结果" `task.md:63` |
| 提交侧结构要求 | 根目录 `GITHUB_URL.txt` 第一行写链接；根目录 `SUBMISSION.md` 写清好任务/好作品/好效果 | `task.md:79,83-88` |
| 执行预算（环境门，不是分项） | 64 次模型请求 / 900 秒 / 单响应 ≤16384 tokens；3 案例 × 每条件 3 次重复；平台自行生成对照 | `task.md:98` |
| 包内**硬**降档（blocked） | `empty_table / encoding_error / db_connect_failed / permission_denied / unsupported_format / parse_error / missing_input / serialization_error` | `mda-REGRESSION-2026-12-19.md:114-123`（27 种 guard 全表） |
| 包内**软**降档（partial） | `missing_column / type_mismatch / division_by_zero / db_query_failed / impute_impossible / row_conservation_violation / unexpected_error / chart_failed / report_placeholder_unresolved / self_check_failed / input_snapshot_failed / duplicate_column_name` | 同上 `:124-135`；`input_snapshot_failed` 现在只在"已复制但哈希/源不符"时触发（`mda-FIX-2026-12-19.md:17-18`） |
| 包内**不改状态**（informational） | `domain_violation / outlier_detected / constant_input / contract_absent / preamble_skipped / encoding_fallback / derived_group / input_snapshot_unavailable` | `:136-142` + `mda_guard.py:42-46`（本轮新增 `input_snapshot_unavailable: informational`） |
| 包内自检 V1–V8 | V1 产物齐全 / V2 占位符 / V3 数字回算 / V4 正文与登记+反向审计 / V5 行数守恒 / V6 契约 / V7 图表落盘 / V8 证据清单；任一 fail → `self_check_failed` → `partial`；V8 在"快照未产出"时 `skip`（soft），哈希或源不一致时 `fail` | `mda_verify.py:434-500`；实测见 §2.4 |
| 退出码 | 默认 `result.json` 写盘即 `rc=0`（即使 partial/blocked）；`--strict` 且非 ok 返回 2；`result.json` 写失败返回 1 | `mda-REGRESSION-2026-12-19.md:110`；自检 E20 打印 `main() 返回 1` |

---

## 2. 现包形状（本机实测，2026-12-21 15:23–15:24）

### 2.1 包体

| 项 | 读数 | 出处 |
|---|---:|---|
| 文件数 | **41**（≤50） | 自检 D1：`实际 41 个文件`；我的 walk 同为 41 |
| 总字节 | **515,447 B**（=503.4 KiB；自检 D3 打印 `503.4 KB`） | `bohrium\p2\mda` 全量 walk |
| 最大单文件 | `scripts\run_analysis.py` **66,331 B = 64.8 KB**（≤500KB） | 同上；`mda-FIX-2026-12-19.md:28` 同值 |
| `__pycache__` / 软链 / 二进制 | 0 / 0 / 0 | 自检 D4：`非法文件=[]；__pycache__=[]`；我的 walk `pycache=[]` |
| 提交字节 | bundle `110,241,447 B`、sha256 `c0b45601a03b4d1f…`、`attempt_id=171103`、`status: submitted`、`used: 4` `limit: 5` `refused: false` | `bohrium\tmp\p2-trace\submit-mda-r3-2026-12-19.log`（UTF-16 解码后） |

目录：根 4 文件（`GITHUB_URL.txt` 68 B、`README.md` 5,104、`SKILL.md` 12,510、`SUBMISSION.md` 13,170）；`evidence\baseline_vs_skill\` 4；`examples\` 3（`case.demo.json` 1,116、`expected_output.md` 4,759、`make_demo_data.py` 10,582）；`references\` 11；`schema\` 1（`result.schema.json` 6,706）；`scripts\` 12；`templates\` 5；`tests\selftest.py` 64,215。

### 2.2 自检（只读、工作目录在包外）

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe bohrium\p2\mda\tests\selftest.py `
  --workdir 'bohrium\tmp\forensics-mda-2026-12-21\selftest-work' `
  --report  'bohrium\tmp\forensics-mda-2026-12-21\selftest-report.json'
```

读数原文（末尾）：

```text
  [PASS] D1 文件数 ≤ 50: 实际 41 个文件
  [PASS] D2 单文件 ≤ 500KB: 无超限文件
  [PASS] D3 总计 ≤ 2MB: 总计 503.4 KB
  [PASS] D4 纯文本且无 __pycache__: 非法文件=[]；__pycache__=[]
共 60 项：通过 60，失败 0，跳过 0；耗时 37.9s
RC=0
```

（`selftest.py:45` 已 `sys.dont_write_bytecode = True`；A 组三案 + demo 均 `status=ok rows=… verify_ok=True`、各 10 张图、回填数字 21/33/33/18。）

### 2.3 `SKILL.md` 工作流与"rubric 映射"

- `## Workflow` **6 步**：① 看现场 ② 跑管线（一条命令）③ 看状态（`status` 必须 `ok`，否则读 `anomalies`）④ 核契约（`contract.unresolved`）⑤ 回算（`mda_verify.py` 八项全 PASS）⑥ 交接（`SKILL.md:47-60`）。
- `## Validation` **6 条**盲验（`:78-98`）；`## Failure modes` 10 行表（`:120-131`）；`## 文件地图`（`:135-146`）。
- **包里没有"维度 → 文件/章节"的显式 rubric 映射表**。实际映射是隐含的，散在三处：
  - `SUBMISSION.md:46-53` 四条关键设计（行数守恒账本 / 数字绑定与回算 / 检查点与失败登记 / 任务边界对齐）→ 对应"结果可核验性、创新证据"；
  - `SUBMISSION.md:55-107` 三案实测 + 公平对照（`evidence\baseline_vs_skill\`）→ 对应"使用增益（质量/效率/增益可验证性）"；
  - `references\innovation.md:1-77` 四条创新点逐条给"证据在哪"→ 对应"创新增益（新增能力/方法改进/创新证据）"；
  - `references\`（11 份）+ `templates\`（5）+ `schema\`（1）+ `examples\`（3）+ `evidence\`（4）→ 对应"生态贡献"。
- 若要做"逐维对勾"，现成材料在上述位置都有，只是**没有一页把它写成表**（这是一个可选的低风险文档候选，但按"文档类难涨分"的经验，本报告不把它单列为候选）。

### 2.4 产物形状（自检 A 组 demo 输出，`…\selftest-work\_out\demo\result.json`）

- 顶层 29 键：`case_id, status, schema, summary, analysis_goal, input, datasets, sources, raw_snapshot, cleaned_table, statistics, figures, output_files, artifacts, quality_report, report, code, rules, log, evidence, anomalies, uncertainty, row_counts, field_dictionary, alignment, change_records, versions, checks, contract`（含 `change_records`、`sources`、`quality_report`、`artifacts`、`output_files`）。
- `checks` 8 项全 `pass`；`quality_report` 内嵌同一 8 项 + `row_counts` + `limitations`（demo：`anomalies_total=1`，仅 `type_mismatch/informational`）。
- `figures[0]` 键：`chart_id, type, title, reason, role, status, engine, files, meta, error`（**没有 `png_note`**，见 §5-C1）。
- `raw_snapshot` 键：`dir, n_files, n_attempted, all_match_source, verification="verified", note, files`。

---

## 3. 历史三版的因果

### 3.1 版本映射（只读复核）

| 版 | attempt | 分 | 提交树 | 文件/字节 | bundle bytes | 证据 |
|---|---:|---:|---|---:|---:|---|
| 试水 | 164068 | 68.3333 | `a131b6f` | 30 / 365,460 | — | `AUDIT-mda-2026-12-16.md:19`；`ledger.json:62` |
| R1 | 167297 | **78** | `155a5ad` | 30 / 411,441 | 110,023,045 | `mda-REGRESSION-2026-12-19.md:12,30,33,43` |
| R2 | 170492 | **71.3333** | `278567b` | 41 / 498,634 | 110,207,821 | `mda-REGRESSION-2026-12-19.md:31,34,46`；`review-fix-2026-12-19\r2-submit-receipts.json:2-11` |
| R3 | 171103 | **83** | `a87ef7b` | 41 / 515,447 | 110,241,447 | `submit-mda-r3-2026-12-19.log`；`mda-FIX-2026-12-19.md:26-36,47-49`；我的 walk |
| 当前 | — | — | `a87ef7b` | 41 / 515,447 | 与 R3 同 | `git -C repo-sync log -1 -- p2/mda` = `a87ef7b 2026-12-19 21:02:32 mda: fix declared docname skip, split snapshot soft/hard states, expose chart roles, cross-check source hashes`；`git status --short -- p2/mda` 为空 |

出分时刻：`poll-171103.log` → `[2026-12-19T13:19:10.609Z] #171103 state=evaluating score=0` / `[2026-12-19T13:36:15.369Z] #171103 state=final score=83`。`170492`：`createdAt=…07:34:40Z, updatedAt=…07:54:39Z, score=71.3333, harbor_status=scored`（回归报告 `:37`）。

> ⚠️ 版本坑（已由回归报告纠正，沿用）：任务单常把 R1 写成 `48e774d`，但 `167297` 实际提交的是 `155a5ad`（`48e774d` 提交于 12-17 14:31，晚于 167297 的 09:29）（`mda-REGRESSION-2026-12-19.md:12,43-44,52`）。

### 3.2 `167297 → 170492`：`155a5ad → 278567b` 改了什么

`git -C repo-sync diff --numstat 155a5ad 278567b -- p2/mda` = **24 文件，+2129/−282**（回归报告 §2 逐文件表 `:72-97`）。按性质分组：

| 组 | 文件（行号来自回归报告表） | 是否改变运行产物 |
|---|---|---|
| 静态文档/契约件（**运行时不被读**） | `references/{caption_statistics,method_selection,qa_checklist}.md`、`references/{missing_codes,unit_conversions}.csv`、`templates/*`×5、`schema/result.schema.json`（191 行新增） | **否**。回归报告 `:72-96` 明确"运行时不读取"；`schema/result.schema.json` "scripts/*.py 不读取该文件"（`:83`） |
| 测试 | `tests/selftest.py` +219/−2（48→55 项） | 否（只在本地跑） |
| 读入/选目标（行为变化，高） | `mda_io.py` +368/−53（前导说明行、重复表头、合成无表头列名、JSONL、SQLite 选表评分、`discover_inputs` 文档过滤）；`mda_case.py` +216/−77（`data/datasets` 归一、递归路径、契约别名、`sources`、**以及误跳过声明数据的回归**）；`mda_schema.py` +299/−74（同义词、`focus_columns`、`_is_group_like_column`、`infer_analysis_plan(task_text=…)`） | 是（但三案正常路径上 `statistics`/`cleaned.csv` 哈希逐个相同） |
| 统计/图表/编排 | `mda_viz.py` +80/−20（组列不画图、顺序、spec 加 `role`——但 `run_analysis` 未落盘）；`run_analysis.py` +268/−24（`_pick_main_table` 评分、task focus、图表上限 8→10、`sources/output_files/artifacts/quality_report`、二次契约解析、S9 快照、V8 失败降 partial） | 是（R2 多 2 张图、多快照与证据字段） |
| **新增降档路径（净风险）** | `mda_guard.py` +1（`input_snapshot_failed: degrading`）；`mda_manifest.py` +72（`snapshot_inputs`）；`mda_verify.py` +31/−4（**V8 改为必须存在 `input_snapshots` 且逐个核对**：`ok_v8 = bool(inputs) and not no_hash and bool(snaps) and not bad_snaps`） | 是（正常路径多出 `evidence/inputs/` 字节 + `manifest.input_snapshots[]` + `result.raw_snapshot`） |

**"本地更强、平台不会给分"的清单（我的判断）**：
1. **静态契约件**（templates 5、references 5、schema 1）：自检项数、文档齐全度、包体都"更强"；但隐藏评分器读的是**运行产物与轨迹**，这些文件在运行时不产生任何字节（回归报告 `:72-96` 逐条写"运行时不读取"）。
2. **自检 48→55 项**：只证明我们自己更严，平台分不受本地自检数影响。
3. **`48e774d` 里的读入/选目标修复**（无表头 `.data`、SQLite 选表、task focus）：本地夹具上更强（`headerless_iris` R1 `partial`→R2 `ok`，回归报告 `:228`），但在披露的三类 UCI 夹具上 `statistics`/`cleaned.csv` 与 R1 逐字节相同（`:244-247`）。**没有证据表明它们被计分**。
4. **`raw snapshot` + V8 硬化**：这是唯一真正改变运行产物、且题面点名"原始快照"（`task.md:72`）的改动——但结果是从 78 掉到 71.33。它同时引入了一条**只在环境/文件名边界触发的新降档路径**（`declared_docname`：显式声明的 `task_data.csv` 被当说明文件跳过→`blocked`；`snapshot_dir_collision`：output 下 `evidence/inputs` 被占→`partial`；见 `mda-FIX-2026-12-19.md:57-64`）。

### 3.3 `170492 → 171103`：`278567b → a87ef7b` 改了什么（diff 级）

`git -C repo-sync diff --stat 278567b a87ef7b -- p2/mda` = **12 文件，+325/−45**（`SKILL.md` 8、`SUBMISSION.md` 8、`README.md` 4、`references/{environment,qa_checklist}.md` 各 2、`schema/result.schema.json` 3、`scripts/mda_case.py` 13、`mda_guard.py` 5、`mda_manifest.py` 20、`mda_verify.py` 63、`run_analysis.py` 90、`tests/selftest.py` 152）。逐 hunk（`git diff` 原文）：

| # | 文件（改动行） | 改法 | 只在边界生效？ |
|---|---|---|---|
| ① | `scripts\mda_case.py:158-160,188-196,220-226` | `meta_names = {"case.json","task.md"} ∪ aux_names`；显式声明路径只跳过 `meta_names`（不再走 `mda_io.is_documentation_file`）；目录自动发现阶段仍过滤 | 是（文件名含 `task/notes/meta/schema` token 且被显式声明才触发） |
| ② | `scripts\mda_guard.py:42-46,70-73` | 新增 `input_snapshot_unavailable: informational`；`input_snapshot_failed` 语义收窄为"已复制但哈希/源不符" | 是（快照写失败/源缺失才触发） |
| ③ | `scripts\mda_manifest.py:62-118` | `snapshot_inputs()`：建目录失败 → 返回 `unavailable=True` 记录；复制/哈希 `OSError` → 清掉半成品、`snapshot=None, unavailable=True` | 是 |
| ④ | `scripts\mda_verify.py:434-500` | V8 重写：`unverified_snaps`（error/unavailable/无 snapshot → soft）与 `bad_snaps`（已复制但文件缺失/sha 不符）分开；**新增 `cross_bad`**（`manifest.inputs[].sha256 != snapshot_sha256` 或 `snapshot` 存在但无 `snapshot_sha256`）；`no_hash` → fail；`bad_snaps or cross_bad` → fail；`produced_snaps==0` → **`skip("V8 证据清单", "原始快照未产出/未核（soft）…不据此判失败")`**；否则 pass | 是（正常案例 `produced_snaps>0` 走 pass 分支，**与 170492 同**） |
| ⑤ | `scripts\run_analysis.py:537` | `rec["role"] = spec.get("role")`（render 后把 `mda_viz` 已选的 role 挂回 chart 记录） | 否（**所有案例都多出 `role` 值**） |
| ⑥ | `scripts\run_analysis.py:921-951` | 新增 `_summarize_snapshots()`：`verified / not_verified / failed` 三态 | 否（字段） |
| ⑦ | `scripts\run_analysis.py:989-1020` | S9：异常/未产出 → `input_snapshot_unavailable`（informational，且 message 只放脱敏文件名）；`matches_source is not True` → 保留 `input_snapshot_failed`（degrading） | 是 |
| ⑧ | `scripts\run_analysis.py:1033-1038` | `figures_rel` 增加 `"role": ch.get("role")` | 否（字段） |
| ⑨ | `scripts\run_analysis.py:1105-1120,1150-1156` | `raw_snapshot` 增 `n_attempted / verification / note`，`n_files` 改为"已产出数"，`dir` 仅在有产出时给；`uncertainty` 增 `snapshot_verification / snapshot_note` | 否（字段） |
| ⑩ | `scripts\run_analysis.py:1233-1246` | 若 V8 fail → 回写 `raw_snapshot.verification="failed"`、`all_match_source=False`、`uncertainty.snapshot_verification="failed"` | 是（V8 fail 才触发） |
| ⑪ | `tests\selftest.py` +152 | 新增 E33–E37（declared docname / 快照 soft 未核 / 篡改 hard fail / `figures[].role` / 源变化交叉核对）；55→60 项 | 否 |

**正常路径（UCI 三案）上 171103 相对 170492 的产物差异 = 仅 ⑤⑧⑨ 三类字段**：`figures[].role`（10 张）、`raw_snapshot.{n_attempted,verification,note}`、`uncertainty.snapshot_{verification,note}`。`statistics`、`cleaned.csv`、图表 SVG、报告数字逐字节同（`mda-FIX-2026-12-19.md:66-74`：三案 `statistics` JSON 规范化 SHA256 相同、`cleaned.csv` 逐字节相同、图 10→10）。

### 3.4 涨 / 掉的最可能原因

| 问题 | 结论 | 置信度 | 依据 |
|---|---|---|---|
| 170492 的 −6.67 是 R2 代码造成的吗？ | **否**（找到的两条回归只在 `task_data.csv` 类文件名、`evidence/inputs` 被占时触发；官方三案为 UCI `concrete_data.csv` / `bezdekIris.data` / `wine.sqlite` 形态，不命中；三案核心产物与 R1 逐字节同） | 中高 | `mda-REGRESSION-2026-12-19.md:304-315`；`mda-FIX-2026-12-19.md:57-64` |
| 那 −6.67 是什么？ | **判分方差**（唯一剩余解释） | 中 | 同包一期实测 `60→76→65→70→82`（`mda-REGRESSION-2026-12-19.md:313`）；`final=(a+b+c)/3` 由整数案分决定 ⇒ 单案 ±10 就会让总分动 ±3.33（`BAND-LAW-2026-12-16.md:22-23`） |
| 171103 的 +11.67 是那三处改动带来的吗？ | **没有机制能支持**。三处改动中只有 `figures[].role` 与两个 snapshot 字段在正常路径可见；它们不改变任何数字、图形、状态 | 高（"不是代码因果"） | §3.3 表；`mda-FIX-2026-12-19.md:74` |
| 那 +11.67 是什么？ | 同上的**方差**；不排除"171103 落在平台链路完全恢复之后"的时序因素（未验证） | 中 | `poll-171103.log`；`ledger.json:7`（12-18 前大面积 `evaluation_error`） |
| 一个反直觉但重要的旁证 | R1（`155a5ad`）连官方 Iris 的无表头 bezdek 变体都读不好（`headerless_iris` R1 `partial` / V4 fail，回归报告 `:228`），却拿到 78；R2 修好了它，却拿到 71.33 ⇒ **这几分不是"代码对数据的正确性"在驱动** | 中 | `mda-REGRESSION-2026-12-19.md:228,244-247` |

→ **给 lead 的口径**：不要写"边界修正必涨"；只能写"本轮又找到一条题面点名、本机复现、静默失败的缺口，修它不伤既有 83"。

---

## 4. 榜上高分的公开信号（只用本地抓取物）

### 4.1 本地有哪些、时效如何

| 文件 | 内容 | 时效/边界 |
|---|---|---|
| `bohrium\tmp\market-research-2026-12-18\mda-top50.json` | 本题最近 50 条 attempt（`total=551`，`totalNonDraft=551`），含 `method/harness/modelTag/score/scorecard/scoringDetails/createdAt/skills` | 抓于 **12-18**：榜首 **162508 = 81.3333**；**84 分那笔与我们的 83 都不在其中** |
| `…\manifests\mda.json` / `mda-low.json` | 上面前 15 / 后 15 条的 `/bundle/manifest`（只有路径、数量、`provenance`，**无内容**） | 同上 |
| `…\our-manifests.json` | 我们各包 manifest | — |
| `bohrium\tmp\armbuild\content\_farm_scan.json`（line 663 附近） | `{"id":"agent-6aefb2fd","att":144,"title":"多步骤数据分析 Agent","n":30,"min":68.333333,"med":71.333333,"max":79,…}` | 早于 12-18 的公开分布抽样：**中位 71.33、max 79** |
| `bohrium\farm\dec_lb.json` | mda 榜首 `枫木 79` | 12-16 前 |
| `bohrium\tmp\p2-trace\discuss-feed-*.json`、`discuss-topic-216-latest.txt` | 全部讨论；**唯一提到本题的是 #216**（ZNN 的 `167370` 未出分求助），**无任何方法/选型信息** | 抓于 12-17/18 |
| `bohrium\status\BAND-LAW-2026-12-16.md:35` | mda：0 分档 2、Partial 5、**Solid 289（60–81.3）**、**Strong 0** | 12-16 |
| `bohrium\status\NEXT-TASK.md:24,44,340`；`ledger.json:56-69` | 现榜：多步Agent **83 / 84**（北化第 2，全站第 2）；前 5 线 81.33 | lead 12-20/21 记 |

### 4.2 高分笔的 `method` / `scorecard`（原文）

- **所有 50 条的 `method` 都是 `"Playground CLI submission"`**，`detail` 都是 `"Submitted by @paper2arm/playground-cli 0.1.61."`；`skills` 全是 `[]`；`upvotes=0`、`traceCount=0`。⇒ **本题没有任何一笔在 `method` 里写方法自述**（与 dataclean/stats 那些"公开配方"不同），"高分选手怎么做的"只能从 manifest 的**文件路径形状**读。
- 前 8 条 `scorecard` 全为 `{"harbor_replay_executed":1,"harbor_reward":…,"harbor_score":…,"trace_score":null}`；`scoringDetails.summary` 全为 `Received and graded in full. Solid — refine for a more complete and rigorous solution.`（与 `BAND-LAW-2026-12-16.md:9-20` 一致）⇒ **没有维度分、没有可读的 rubric 明细**。
- 高分 harness 混杂：`162508`=Claude Code + deepseek-harness + deepseek-flash；`165927`=harbor-lbg；`166156`=harbor-lbg；`163642`=Claude Code/opencode ⇒ harness 不是分水岭（与 `SCORING-RESEARCH-2026-12-15.md:160-172` 同）。

### 4.3 高分包的形状（manifest 路径，非内容）

- **162508（HH，81.33，45 文件，12-14）**：`outputs/` 下有
  - `examples\output\`：`report.md, result.json, verification.json, quality_report.md, captions.md, cleaned.csv, cleaned_data.csv, analysis_results.csv, assumption_checks.csv, figures\Figure1.svg`——**一整份可检视的示例输出**；
  - `examples\plans\{clean_plan,stats_plan,figure_plan}.json`、`examples\{case.json,iris.csv,task.md,report_template.md,workflow_plan.json,README.md}`；
  - `references\` 至少 13 份：`analysis_plan_schema.md, caption_statistics.md, chart_selection.md, clean_plan_schema.md, cleaning_playbook.md, data_dictionary_template.csv, encoding_accessibility.md, figure_plan_schema.md, journal_export.md, …`（清单见 `manifests\mda.json` 第 1 条）；
  - 另有 `templates\`、`schema\`、`verify` 类脚本。
- **166156（77.0，17 文件）**：`examples\synthetic\{answer.json,case.json,create_sqlite.py,pipeline_plan.json,review.json,source.csv,workorder.md}` + `references\{checkpoints-and-failure,plan-schema,statistics-and-verification}.md` + `scripts\{finalize,inventory,pipeline,selftest,verify}.py`。
- **低分侧（`mda-low.json`，72.67–73.33）**：多为 5–15 文件、无 `examples\output\`、references 仅 1–3 份（如 160852 仅 5 文件、110019 仅 7 文件含 `RUBRIC.md`）。
- top 15 vs bottom 15 的占比差（`MARKET-RESEARCH-2026-12-18.md:58`）：mda 的 `examples 80% vs 46%`、`references 90% vs 46%`、`templates 50% vs 8%`、`schema 40% vs 15%`、`verify 80% vs 38%`。
- 对照我们（41 文件）：`templates\`(5)、`schema\`(1)、`references\`(11) 已补齐（R2 增补）；**仍缺的是"一整份落盘的示例输出"**（只有 `examples\expected_output.md` 的摘录）与 `captions.md/quality_report.md` 这类**独立文件**（我们只有 `result.json.quality_report` 字段）。

### 4.4 相关性读法（不是因果）

- 与 81.33 笔相比，我们缺的只有"示例输出目录"与若干 references 主题（cleaning_playbook / chart_selection / encoding_accessibility / journal_export）；强项（行数账本、数字回算、反向审计、快照、自检 60 项）是 81.33 笔 manifest 里看不到的（manifest 只给路径）。⇒ **不能从"有没有某个文件"推出分数**（`MARKET-RESEARCH-2026-12-18.md:22,64` 自己也这么写）。

---

## 5. 改动候选清单（按"证据强度 × 可评分性"排序）

> 说明：以下均为**建议**，本轮未改任何包。每条给 ①命中维度 ②改哪一段（路径+行号+现有片段）③为何平台能读到 ④风险 ⑤置信度。

### C1（★首选）箱线图 PNG 预览永远失败 + 失败原因被吞：修 `labels=` → `tick_labels=`，并把 `png_note` 落进 `result.json`

① **命中维度**
- 实际效果-结果完整性 5（题面要求的预览缺失）与结果可核验性 5（评审看不到 3 张最关键的"组间差异"图的位图预览）
- 可靠体验-运行稳定性 4 / 异常处理 3（异常被静默吞掉，结果里查不到）
- 题面原句：`Editable Office/slide/diagram outputs should also have real rendered PDF/PNG previews for inspection`（`task.md:96`）；`图表选择` 是题面点名的检查点（`task.md:21,29`）

② **改哪里（现有片段）**
- `scripts\mda_viz.py:589`：
  ```python
  ax.boxplot([buckets[g] for g in levels], labels=levels)
  ```
- `scripts\mda_viz.py:550-558`：PNG 只走 `_matplotlib_png`；失败只写进**内存** `rec["png_note"]`（`rec` 只在进程内）：
  ```python
  ok, err = _matplotlib_png(spec, table, png_path)
  if ok: rec["files"]["png"] = png_path; rec["engine"] = "svg-stdlib+matplotlib"
  else:  rec["png_note"] = err
  ```
- `scripts\run_analysis.py:1033-1038`：`figures_rel` 逐键复制时**没有 `png_note`**（与 12-18 漏 `role` 同一个坑）：
  ```python
  figures_rel.append({"chart_id":…, "reason":…, "role": ch.get("role"),
      "status":…, "engine":…, "files": files, "meta":…, "error": ch.get("error")})
  ```
- 建议改法：`boxplot` 用 `tick_labels=levels`（matplotlib ≥3.9），`except TypeError:` 回退 `labels=levels`（旧版）；`figures_rel` 增 `"png_note": ch.get("png_note")`；可选：`png_note` 非空时登记一条 `informational`（**不要 degrading**）的 `chart_png_unavailable`，或在 `quality_report` 里列 `n_png / n_svg`。`schema\result.schema.json` 全对象 `additionalProperties: true`（`:24,66,193`），加字段不破 schema。

③ **为什么这会改变平台能读到的产物**
- 三个固定案例**每个都会生成 box 图**：Iris 有 `species`、Wine 有 `class`、Concrete 无类别列 → 管线派生 `age_band`（`SKILL.md:70`；我的 selftest 三案各 10 张图，其中 3 张 `box__…__by__…`）。修好后每次运行 `figures\*.png` 从 **7/10 → 10/10**，`result.json.figures[]` 从 10 条只有 `files.svg` 的 box 记录变成带 `files.png`；评审/评分器直接能"看"到组间差异图。
- 本机**已复现**（探针只写 tmp）：`mda_viz._matplotlib_png(boxplot spec)` → `(False, "matplotlib 渲染失败（TypeError: Axes.boxplot() got an unexpected keyword argument 'labels'. Did you mean 'label'?）；SVG 已交付")`（matplotlib **3.11.2**，Python 3.14.6）。
- 自检 B1 原文：`10 张图：SVG 10 个，PNG 7 个，缺失 []`；demo 输出目录实测只有 3 个 `box__*.svg`、无同名 png；`quality_report.checks[V7]` 写 `10 张图、17 个文件全部落盘`（17 = 10 SVG + 7 PNG）。
- V7 的判据只看 `files` 非空/落盘（"至少 SVG"），所以**失败到今天都是绿的**。

④ **风险**
- 对 83 成绩面：**不伤**（SVG 字节、`statistics`、`cleaned.csv`、报告、`checks` 均不变；只多出 3 个 PNG 文件与 `result.json` 的 `png_note` 键）。
- 是否新增硬门：**否**（`png_note` 是信息字段；若加 anomaly 也定 `informational`）。
- 正常样例会不会 fail：不会——但要同步 B1 断言（`PNG 7 个` → 期望 `10 个`/`SVG==PNG==10`）并重跑 60 项；`result.json` 的字节会变（B3 比的是"同输入两次运行一致"，两次都带 `png_note`，仍一致）。
- 盲区：PNG 只在容器**有 matplotlib** 时存在；没有 matplotlib 时仍是 0 张 PNG（见 C5）。

⑤ **置信度**：**"这是真缺陷、修了必变产物" = 高**（复现原文在手）；**"平台会因此 +1" = 中低**（题面原句支持，但无法证明评分器查 PNG）。

---

### C2（次选，零风险）`SKILL.md` 命令可执行性保险：`python3`/`python` 双写 + 明示 Skill 根目录

① **命中维度**：可靠体验-调用与易用性 3 / 运行稳定性 4；实际效果-任务完成度 15（命令找不到 → 首轮失败 → 可能白烧请求或退化为手写脚本）

② **改哪里**
- `SKILL.md:50`：`python scripts/run_analysis.py --input /input --output /app/output --work /app/work`（`SKILL.md:57,81,88,115`、`README.md` 快速开始、`references\environment.md:34-38` 同形，全是**相对路径**且写 `python`）。
- 现状：`SKILL.md` 全文**没有任何一处**提到 `/skills/weekly-skill`（grep 只命中 `references\environment.md:25-26`）。
- 建议改法：显式写"先 `cd` 到含 `SKILL.md` 的目录（平台挂载点为 `/skills/weekly-skill`）"，命令写成 `python3 scripts/run_analysis.py …`（若无 `python3` 用 `python`），并加一句"若报找不到文件，`ls` 确认脚本所在目录后重试"；README/environment 同步。

③ **为什么这是可被评分的**：题面写明 `The evaluator installs the actual Skill under /skills/weekly-skill, then runs official DeepSeek Harness on each fixed original case`（`task.md:94`）；harness 的 cwd 不保证是 Skill 根。`references\environment.md:26` 声称"脚本用 `os.path.dirname(__file__)` 定位，不依赖 cwd"——这只对**脚本内部**成立，**入口命令行仍是相对路径**。命令失败会直接出现在轨迹里（调用与易用性、运行稳定性两维的考察对象正是"能否触发和调用/重复运行是否稳定"）。

④ **风险**：只改文档，本机自检仍 60/60；无新硬门。**未验证**：平台容器里解释器名（`python` or `python3`）与 cwd（所以采用"双写"而非替换，避免押错）。

⑤ **置信度**：**"这是真实的可执行性隐患" = 中高**（逻辑+题面原句）；**"平台会因此 +1" = 中低**。

---

### C3（顺手，必做级的小修）过期计数：`references\environment.md:31`

① **命中维度**：生态贡献-文档完整性 3；交付标准"说明与提交版本一致"（`task.md:62`，`其他人或 Agent 可按说明独立使用，说明与提交版本一致`）

② **改哪里**：`references\environment.md:31`
```text
| 文本资源上限 | ≤50 个 UTF-8 文件、单文件 ≤500KB、总 ≤2MB、无符号链接 | 当前 30 个文件、约 456 KB（`tests/selftest.py` D1–D4 每次验） |
```
→ `当前 41 个文件、约 503.4 KB（最大单文件 scripts/run_analysis.py 64.8 KB）`。全包 grep `30 个文件|456` 只此一处过期（另有两处 `123.456` 是 E14 注入值，非过期）。

③ **为什么平台能读到**：`references\` 是评审/Agent 可读文本；"当前 30 个文件"与实交 41 个文件直接矛盾，属题面点名的"说明与提交版本一致"缺口。零运行影响。

④ **风险**：无（纯文本；不新增硬门；不影响任何产物字节/自检断言）。

⑤ **置信度**：**"是缺陷" = 高**（实测 41 / 515,447 B / selftest D1-D3 原文）；**"单独能涨分" = 低**（应作为搭车项，不单交）。

---

### C4（改动量中–大）补齐"一整份落盘的示例输出" `examples\demo_output\`（对标 81.33 的 `162508`）；可选附带 `result.json.baseline_comparison`

① **命中维度**：生态贡献-资源可复用性 4 / 文档完整性 3；使用增益-增益可验证性 5；题面交付要求"最小调用示例：至少一组输入、调用方式和**示意输出**；示意输出须标明为示例"（`task.md:63`）

② **改哪里 / 增什么**
- 现有：`examples\case.demo.json`（输入）、`examples\make_demo_data.py`（生成器）、`examples\expected_output.md`（**摘录** report/result 片段，非完整产物）。
- 增：`examples\demo_output\`（由 `make_demo_data.py` 合成数据跑出，文件头显式标"示例输出，非正式案例结果"）：`report.md`、`result.json`、`verification.json`（或 `checks` 摘录）、`results\cleaned.csv`、`figures\` 里 1 张代表性 SVG（如 `box__…svg`）、`captions.md`、`quality_report.md`；并在 `examples\README.md` 写"怎么用这条命令重生成"与"**不是**正式案例答案"。
- 可选：`result.json` 增 `baseline_comparison{}`（七维：图型选择/坐标轴/编码可读性/标注图注/导出规格/复现证据/异常降级；每项给"典型失败—本包处理—证据路径—本地实测读数"，**注明不是平台白板分数**，读数取 `evidence\baseline_vs_skill\results.json` 已有实测）。

③ **为什么平台能读到**：示例输出是评审/Agent 直接可打开的产物（81.33 笔的 manifest 就有 `examples\output\{report.md,result.json,verification.json,quality_report.md,captions.md,Figure1.svg,…}`，见 `manifests\mda.json` 第 1 条）；`result.json.baseline_comparison` 则直接出现在每案运行产物里，把"增益可验证性"从静态附件搬进被判分的那份 JSON。

④ **风险（两条都要明写）**
- **文件数**：41 → 若加 7–9 个文件就是 **48–50，贴死上限 50**；超 1 个就整单不合法（`task.md:98`）。⇒ 必须精确计数、留余量（建议 ≤48），或同时合并/精简现有文件。
- **题面禁令**：`Do not submit prepared answers or formal test outputs.`（`task.md:94`）。示例输出只能用**合成 demo 数据**（`make_demo_data.py`）、必须逐文件标"示例"，且不得长得像三个固定 UCI 案例的答案（否则踩红线）。`baseline_comparison` 若写成像"自报分数"也会撞 `do not invent benchmark scores`（`task.md:98`）⇒ 只能写"本地代理地基线 vs 本包"的**实测对照**，不得称平台分。
- 不新增硬门、不影响运行状态。

⑤ **置信度**：**"结构先例存在" = 中**（81.33 笔的 manifest 是事实；但 manifest 无内容，不能证明是它拿的分）；**"能涨 1 分" = 低–中**。按 lead 记录的经验（"在已经不错的包上做小增量基本不涨"），这条更像**为使用增益/生态贡献两维补可见证据**，不宜当唯一改动。

---

### C5（改动量最大 = "冲 84–85 全站第一"若必须押一条大改）纯标准库 PNG 光栅器：无 matplotlib 也保证 10/10 PNG 预览

① **命中维度**：实际效果-结果完整性 5、结果可核验性 5；可靠体验-运行稳定性 4（不同环境都能出预览）；题面 `real rendered PDF/PNG previews`（`task.md:96`）。类别上属于 lead 总结的"唯一反复有效"的第二类——**环境/版本边界**（`NEXT-TASK.md:305-311`：dataclean 边界 +3、mda 边界 +11.67）。

② **改哪里 / 增什么**
- 现状：`mda_viz.py:566-573` —— PNG **只**来自 `import matplotlib`；失败返回 `"matplotlib 不可用（ModuleNotFoundError）；SVG 已交付"`。本机探针（`sys.modules["matplotlib"]=None` 模拟容器无 matplotlib，只写 tmp）：
  ```text
  bar_counts | engine: svg-stdlib | files: {'svg': '…\\bar_counts_x.svg'} | png_note: matplotlib 不可用（ModuleNotFoundError）；SVG 已交付
  ```
  ⇒ 无 matplotlib 时**一张 PNG 都没有**（整条预览维度 0 分依据）。
- 增：`scripts\mda_viz_png.py`（新文件，纯标准库 `zlib+struct`，从 `Svg` 的原语 `rect/line/polyline/circle`（`mda_viz.py:222-243`）直接光栅化；文字可画为占位方块或可选点阵字），并在 `mda_viz.render` 的 `_matplotlib_png` 失败分支之后兜底调用它；`engine` 记 `svg-stdlib+png-stdlib`。全部 10 类图都能出 PNG（含 box）。
- 自检增断言：无 matplotlib 模拟下 `figures` 的 `files.png` 数 == `files.svg` 数，且 PNG 魔数 + 非零字节 + 可被 `zlib`/尺寸头校验。

③ **为什么平台能读到**：PNG 是落盘在 `/app/output/figures/` 的真实产物；若官方容器没装 matplotlib（仓库里 `environment/resources.yaml` 不在我们手上，**无法确认**），当前产物就是"只有 SVG"；C5 后无论装没装都有 PNG 预览。它同时把 C1 的 3 张 box 覆盖掉。

④ **风险**：中。新增 1 文件（41→42，安全）、约 10–15KB；工程量 ~200–300 行、需盲验"PNG 能被真实查看器打开"（本机无 Pillow 时至少校验 PNG 签名/IHDR/IDAT 解压）；兜底只进 `informational`，**不得**新增硬门；若光栅器有 bug，最坏是预览质量差，但绝不能影响 SVG/统计/状态（必须 try/except 包裹）。SVG 字节与统计数字不变。

⑤ **置信度**：**"当前无 matplotlib 即无 PNG" = 高**（探针 + 代码路径）；**"平台容器无 matplotlib" = 未知（低–中）**；**"因此 +1" = 中低**。证据强度弱于 C1（C1 是"有 matplotlib 也坏"，C5 是"可能没 matplotlib"）。

---

### 5.1 给 lead 的组合建议（若决定动这一笔）

- **最小高置信组合 = C1 + C3（+ C2 文档保险）**：全部落在"三分"小修，既有 83 的数值/状态/自检一项不动；新增的只是 3 张 PNG/案、`result.json.figures[].png_note` 与两处文档行。文件数 41 不变。
- **若要"大改一次" = C1 + C2 + C3 + C5（± C4 时严格控制文件数 ≤48）**：把"预览"这条题面明写的交付要求补到任何环境都成立。**但必须诚实：C4/C5 的证据是"题面有要求 + 本地复现缺口"，不是"平台上有人这么做就得了高分"。**
- **不建议**回滚任何 R1/R2 修复，也不建议为了"像 top"而堆 references（本轮 grep 显示我们 references 已 11 份，多于 81.33 笔 manifest 里能数出的主题缺口）。

---

## 6. 我验不了什么（明写）

| # | 验不了的事 | 为什么 | 影响 |
|---|---|---|---|
| 1 | 隐藏评分器 `tests/test.sh`、16 个评分点的**实际**打分细则与权重实现 | 平台不给（`SCORING-RESEARCH-2026-12-15.md:60-77`）；本轮又禁止联网/调 API | 所有"命中维度"只能按**题面文字**对，不能证明评分器真按此扣/给分 |
| 2 | 三个固定案例的**分案例整数分**（`(a+b+c)/3` 的 a/b/c） | `scorecard` 只有总分；`attempt logs` 需题主权限（`mda-REGRESSION-2026-12-19.md:312`） | 无法算"修 1 个案能涨多少"；只能从三整数平均推 ±1 的粒度 |
| 3 | 84 分那一笔是谁、交了什么 | 本地 `mda-top50.json` 抓于 12-18（max 81.33）；比赛期平台不公开他人包（`SCORING-RESEARCH-2026-12-15.md:116-133`） | 只看得到"现榜 84"这一事实（`NEXT-TASK.md:44,340`），看不到配方 |
| 4 | 官方三案真实 `case.json`/`task.md`/`output_contract` 字段与**文件名** | 仓库只有题面（`task.md:107` 写 UCI Concrete/Iris bezdek/Wine SQLite）与自造夹具；本机 `_eval` 无 mda 夹具（`AUDIT-mda-2026-12-16.md:356`） | 无法确认 `task_data.csv` 类 docname 与 `evidence/inputs` 碰撞两条边界**是否真的命中过** 170492 |
| 5 | 官方容器里 `python`/`python3` 哪个在 PATH、harness 的 cwd、是否装了 matplotlib、matplotlib 版本 | `environment/resources.yaml` 不在我们仓库；本轮不联网 | C2/C5 的"必要性"只能按题面与本地复现推，不能确证 |
| 6 | 171103 的 +11.67 是否纯方差 | 需要同一棵树重复交才能测，而只剩 1 笔额度 | 只能给"无因果机制 + 历史同包 60→82 波动"的**中置信度**判断，不是定论 |
| 7 | GitHub 链接未登录可访问性 / 仓库当前是否公开指向 `p2/mda` | 本轮约束只读本地；`GITHUB_URL.txt` 只核了内容 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p2/mda` | 若该链接当时不可公开打开，GitHub 5 分可能为 0；无法在线复核 |
| 8 | 修复 C1 后平台分是否真的上涨 | 本机只证明"产物会多出 3 张 PNG/案 + `png_note` 字段"，**没有**模拟隐藏评分器 | C1 的"平台给分"置信度只能标中低 |
| 9 | C5 的 PNG 光栅器在 Linux/无 Pillow 环境被真实查看器打开的效果 | 本轮只是候选，未实现 | 若实施必须另开盲验（含 PNG 文件头/IDAT 校验） |
| 10 | 平台对 `/app/output` 的体积上限 / 是否复用旧 output 目录 | 回归报告已列未验证（`mda-REGRESSION-2026-12-19.md:368`） | C1 多 3 张 PNG 的体积增量（~百 KB 级）风险可忽略，但上限未知 |

---

## 附：本轮只读证据索引（我生成的临时物）

- `bohrium\tmp\forensics-mda-2026-12-21\selftest-work\`：自检工作目录（`_out\{iris_like,wine_like,concrete_like,demo}`、`_inj\*`、`_e\*`），只写 tmp。
- `bohrium\tmp\forensics-mda-2026-12-21\selftest-report.json`：60 项逐条 JSON。
- `bohrium\tmp\forensics-mda-2026-12-21\png-probe\box_probe.png`、`png-probe\nompl\bar_counts_x.svg`：两个只写 tmp 的 PNG 探针留下的文件（box 探针因 TypeError 未产出 PNG；nompl 探针用 `sys.modules["matplotlib"]=None` 模拟无 matplotlib）。
- 读过的关键原文：`bohrium\p2\mda\SKILL.md`、`SUBMISSION.md`、`README.md`、`references\{environment,innovation}.md`、`scripts\{mda_viz,run_analysis}.py`（指定行）、`tests\selftest.py:1100-1222`；`bohrium\status\{mda-FIX-2026-12-19,mda-REGRESSION-2026-12-19,TASK-mda-FIX-2026-12-19,AUDIT-mda-2026-12-16,BAND-LAW-2026-12-16,SCORING-RESEARCH-2026-12-15,MARKET-RESEARCH-2026-12-18,NEXT-TASK}.md`；`bohrium\p2\_eval\ledger.json`；`bohrium\tmp\p2-trace\{poll-171103.log,submit-mda-r3-2026-12-19.log}`；`bohrium\tmp\review-fix-2026-12-19\r2-submit-receipts.json`；`bohrium\tmp\market-research-2026-12-18\{mda-top50.json,manifests\mda.json,manifests\mda-low.json}`。
