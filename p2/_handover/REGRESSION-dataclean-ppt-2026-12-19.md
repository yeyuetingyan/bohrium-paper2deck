# T1 回归诊断 · `p2/dataclean` 与 `p2/ppt`

**日期**：2026-12-19（北京）
**对象**：R1 较基线在本地可复现的行为差异；目标是为「R1 两题均下跌」找出可核验的嫌疑点，并给出回滚建议。
**分数背景**：dataclean 基线 `160409=70.6667` → R1 `167605=66.6667`（−4.0）；ppt（模板适配 `ppt-710fbc72`）基线 `161971=66.6667` → R1 `167609=63.3333`（−3.33）。本文只对代码行为做本地对照，**不**把本地夹具结果说成平台隐藏案例结果。

---

## 1. 版本、材料与复现入口

| 项目 | dataclean | ppt |
|---|---|---|
| 基线 | `bb4905a`（`p2/dataclean` 22 文件） | 基线代理 `f4841d3`（22 文件 / 337,528 B）/ 首次发布 `f8c7c4d`（21 文件 / 324,513 B）；`bb4905a` 时 `p2/ppt` 尚不存在，不能把 `bb4905a` 当 ppt 基线 |
| R1 | `48e774d` | `48e774d` |
| 本地提取 | `bohrium/tmp/regression-2026-12-19/dc-old/p2/dataclean`、`dc-r1/p2/dataclean` | `ppt-base/p2/ppt`（f4841d3）、`ppt-r1/p2/ppt` |
| 全量 diff | `bohrium/tmp/regression-2026-12-19/dc-full.diff`（`bb4905a..48e774d`，98,224 B，1804 行） | `bohrium/tmp/regression-2026-12-19/ppt-full.diff`（`f4841d3..48e774d`，124,015 B，2044 行） |
| 当前本地包 | `bohrium/p2/dataclean`（R2，89/89，30 文件/422,748 B） | `bohrium/p2/ppt`（R2，9/9 阶段，30 文件/509,943 B） |

> 说明：R1 的 git 提交范围为 `bb4905a..48e774d`（dataclean）和 `f4841d3..48e774d`（ppt）。所有复现命令均在 `D:\肥鱼工作区\波尔比赛` 下用 `D:\Python\python.exe`，设 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`；夹具与输出全部落在 `bohrium/tmp/regression-2026-12-19/`。

---

## 2. diff 表（文件级）

### 2.1 dataclean（`bb4905a..48e774d`）

`git -C repo-sync diff --numstat bb4905a 48e774d -- p2/dataclean`：

| 文件 | + / − | 性质 | 主要变化 |
|---|---:|---|---|
| `README.md` | 20/9 | 文档 | 宽表、契约、单位/`R20` 说明 |
| `SKILL.md` | 12/6 | 文档 | 同上 |
| `SUBMISSION.md` | 13/5 | 文档 | 同上 |
| `V-FIXES.md` | 2/2 | 文档 | 修复记录 |
| `references/field-map.json` | 4/2 | 数据表 | 宽表/字段别名 |
| `references/unit-table.md` | 15/5 | 数据表 | `µ`/`μ`、`mg/L`/`µg/mL`、`mmol/L`、体积、`‰` |
| `scripts/clean_assemble.py` | 177/7 | **代码（高风险）** | 契约别名/根层输出字段、`decisions` 严格类型与坏 JSON 记账、`verification.json` 文件清单、workorder evidence；部分为补能力，部分改已有输出形态 |
| `scripts/clean_kit.py` | 87/8 | **代码（高风险）** | `norm_unit_text`、单位别名、`parse_number` 逐 token 改千分位/小数逗号、`read_json_checked` |
| `scripts/clean_prep.py` | 217/15 | **代码（高风险）** | `AUX_NAME_RE`、嵌套 `materials/inputs` 发现、候选评分、目录扫描跳过字典/工单/README/task、`.txt` 严格表头判定、`payload` 返回 |
| `scripts/clean_qc.py` | 22/3 | 代码（行为变化） | `_unit_sig` 同量纲同倍率等价、NS 归一 |
| `scripts/clean_spec.py` | 289/32 | **代码（高风险）** | `CONTRACT_KEYS` 扩充、`null`/`materials` 处理、字典/工单自动发现、`load_contract` 完全重写（列表/对象/JSON Schema/wrapper/表格/文本） |
| `tests/selftest.py` | 203/0 | 测试 | 新增 K 组 12 项（自检 70→82） |
| `tests/selftest-report.json` | 63/3 | 报告 | 自检读数更新 |

### 2.2 ppt（`f4841d3..48e774d`）

`git -C repo-sync diff --numstat f4841d3 48e774d -- p2/ppt`：

| 文件 | + / − | 性质 | 主要变化 |
|---|---:|---|---|
| `README.md` | 43/19 | 文档 | 新检查、工单、数字/渲染核对说明 |
| `SKILL.md` | 55/10 | 文档 | 工作流加入 `audit_numbers`、`check_render`、`--case`、`--workorder-report` |
| `SUBMISSION.md` | 24/12 | 文档 | 同上 |
| `references/plan-schema.md` | 9/4 | 文档 | `slide_count` 精确页数、工单字段 |
| `references/scoring-map.md` | 5/5 | 文档 | 评分映射更新 |
| `scripts/_deps.py` | 67/0 | 新脚本 | 依赖探测/降级记录 |
| `scripts/audit_numbers.py` | 553/0 | **新脚本（高风险）** | 页面数字与源材料一致性审计、化学式下标豁免 |
| `scripts/check_render.py` | 388/0 | **新脚本（高风险）** | 重开 PDF 核对字体/尺寸/溢出/裁切 |
| `scripts/make_result.py` | 218/7 | **代码（高风险）** | 新增 `numbers_traceable`、`render_pdf_reverified`、`workorder_items_resolved`；工单报告自动发现；`exceptions` 允许空列表 |
| `scripts/plan_assist.py` | 23/2 | 代码（行为变化） | `case_slide_limit` 读 `slide_count` |
| `scripts/selftest.py` | 20/3 | 测试 | 加 `case.json`、`--case`、工单自动发现 |
| `scripts/validate_plan.py` | 55/2 | 代码（行为变化） | `--case` 下 `slide_count` 精确相等为硬错 |

---

## 3. dataclean：逐嫌疑点与本地 before/after

### 3.1 复现方法

公共夹具：从各版本包内 `examples/` 复制输入；两条命令依次跑：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
# prep
D:\Python\python.exe bohrium\tmp\regression-2026-12-19\dc-old\p2\dataclean\scripts\clean_prep.py `
  --case <case.json> --out <work>
# assemble
D:\Python\python.exe bohrium\tmp\regression-2026-12-19\dc-old\p2\dataclean\scripts\clean_assemble.py `
  --case <case.json> --work <work> --out <out>
```

（R1 侧把 `dc-old` 换成 `dc-r1`。`decisions.json` 如存在先复制到 `<work>/decisions.json`。）

### 3.2 夹具 A：官方示例 `examples/case.json`

两者 rc=0、status=ok，核心读数完全相同：

```json
// dc-old
{"status": "ok", "case_id": "example-clean-01", "rows_in": 11, "rows_out": 9,
 "changes": 7, "pending": 1, "faults": 0, "faults_repaired": 0, "sentinels": 0,
 "qc_violations": 0, "dictionary_metrics": 0, "workorder": {},
 "contract_fields": 0, "contract_unresolved": [],
 "checks_passed": 29, "checks_total": 29, "failed_hard": [], "failed_soft": []}

// dc-r1
{"status": "ok", "case_id": "example-clean-01", "rows_in": 11, "rows_out": 9,
 "changes": 7, "pending": 1, "faults": 0, "faults_repaired": 0, "sentinels": 0,
 "qc_violations": 0, "dictionary_metrics": 0, "workorder": {},
 "contract_fields": 0, "contract_unresolved": [],
 "checks_passed": 29, "checks_total": 29, "failed_hard": [], "failed_soft": []}
```

R1 仅在 `result.json` 增加 `summary`、`verification.json` 及根层别名字段；核心结果未变。
`examples/faulty` 同样一致：旧版 `rows_in=14 rows_out=13 changes=8 pending=7 faults=14 faults_repaired=2 qc_violations=1 checks 30/30`；R1 逐项相同，仅多 `summary` / `verification.json`。
**结论**：随包公开夹具跑不出回归；两个分数的差异只能来自隐藏案例的输入形态或生成行为。

### 3.3 嫌疑点 D1（高）：`.txt` 严格表头判定把原本可读的文本表判成 `failed/no_rows`

- 位置：`scripts/clean_prep.py` 的 `_looks_tabular(text, strict=(ext == ".txt"))`。
- 变化：R1 要求 `.txt` 表头看起来像表（列名带已知字段语义/数据类型/单位等）；旧版只要文件里出现 `,` 或 `\t` 就当表格读。
- 复现夹具 `bohrium/tmp/regression-2026-12-19/fixtures/txt-generic/`：
  - `case.json`: `{"case_id":"txt-generic","task":"clean"}`
  - `data.txt`: `a,b\n1,2\n3,4\n`

**before（dc-old）**：
```json
{"clean_prep.py": {"rc": 0, "out": "\"source\": \"file:data.txt\", \"rows\": 2, \"mapped_fields\": 0, \"unmapped\": 2, ..."},
 "clean_assemble.py": {"rc": 0, "out": "... \"status\": \"partial\" ... rows_out\": 2, \"pending\": 2 ..."}}
```
**after（dc-r1）**：
```json
{"clean_prep.py": {"rc": 2, "out": "{\"status\": \"failed\", \"reason\": \"no_rows\"}"},
 "clean_assemble.py": {"rc": 2, "out": "{\"status\": \"failed\", \"reason\": \"no_plan\"}"},
 "result": {"status": "failed", "rows": 0, "result_obj": {"rows": 0}}}
```
影响：只要隐藏案例的数据文件是 `.txt`（或扩展名不标准）且表头是 `a,b` / `x,y` 这类无语义列名，R1 直接 `failed`；旧版至少能读入并交 partial。这是明确的**改已有行为**，不是补能力。建议回滚该严格判定（或仅在表头/正文像 prose 时拒绝，保留旧的可读兜底）。

### 3.4 嫌疑点 D2（高）：自动发现字典后，解析失败从“未声明”变成硬失败 `blocked`

- 位置：`scripts/clean_spec.py` 新增 `_discover_file` + `load_dictionary`；`scripts/clean_assemble.py` 的 `dictionary_read` 检查。
- 变化：旧版不主动扫案例目录里的 `dictionary.md`；R1 会把同目录/`materials` 里的 `dictionary*` 自动当输入，且只要文件存在就标记 `present=true`。如果解析器没抽出指标（`found=false`），`dictionary_read` 判硬失败。
- 复现夹具 `.../fixtures/prose-dict/`：`dictionary.md` 是纯文字说明（无表格），`case.json` 声明了简单内联表（`material,metric,value,unit`，2 行 PCE），未声明字典路径。

**before（dc-old）**：
```json
{"clean_assemble.py": {"rc": 0}, "result": {"status": "ok", "failed_hard": [], "failed_soft": []}}
```
**after（dc-r1）**：
```json
{"clean_assemble.py": {"rc": 2}, "result": {"status": "blocked",
 "failed_hard": ["dictionary_read"], "failed_soft": []},
 "dictionary.found": false}
```
对照组 `.../fixtures/table-dict/`（可解析的 Markdown 表字典）：旧版 `ok / dictionary_metrics=0`，R1 `ok / dictionary_metrics=1`；这是**新增能力**，保留。问题在“自动发现 + 解析失败硬判死”：隐藏案例若带一份 R1 解析不了的字典格式（YAML、prose、无表头、嵌套字段），旧版反而能过，R1 会被钉成 blocked。
建议：自动发现只在解析出至少一条指标（或明确声明路径）时算 `present=true`；解析失败按 `uncertainty`/soft 记录，不要升级成硬失败；同时允许回退到旧版行为。

### 3.5 其他已测试的行为变化（非明确回归）

| 夹具 | before | after | 判断 |
|---|---|---|---|
| `fixtures/comma`（值 `"1,234"`） | `ok`, rows 2 | `ok`, rows 2 | `parse_number` 改了千分位逻辑；状态不变，属于修数能力 |
| `fixtures/nullcontract`（`output_contract: null`） | `clean_assemble rc=2`（旧版把 null 当已声明契约→硬失败） | `ok`（R1 视为未声明） | 明确修复，对应 AUDIT 低优先③ |
| `fixtures/prose-wo`（prose `workorder.md`） | `ok`，`workorder_items=0` | `ok`，`workorder_items=1`、状态仍 ok | 行为变化但不降级；可保留 |

### 3.6 dataclean 结论

- **不是整包回滚**：R2 的宽表投影、契约字段、可逆单位、坏 JSON 记账等是已被自检覆盖的增量，整包回退会丢掉 R1/R2 的修复。
- **建议 ② 回滚嫌疑点、保留其余**：只收回两个“把旧版可过案例变死”的点：
  1. 恢复 `.txt` 宽松读入（保留 aux 文件名跳过与 prose 判断，但不要把语义不明的两列表头直接判 `no_rows`）；
  2. 自动发现字典/工单解析失败时不得设为硬 `dictionary_read` / 阻断；只有显式声明路径且不可读才 hard，自动发现但没抽出内容按 `uncertainty` 记录。
- 若必须 ①：`bb4905a` 的 dataclean 可复现 70.67，但会丢掉 R2 宽表/契约；证据上不优先。
- 无法仅凭本地证明隐藏案例一定命中 D1/D2；但这两点足够解释“同一套公开夹具完全不变、隐藏分却掉 4 分”的机制，且修复成本低、无副作用，建议在下一版合并。

---

## 4. ppt：逐嫌疑点与本地 before/after

### 4.1 复现夹具

用 `ppt-r1` 自检 `--keep` 留下的同一套真实夹具，复制到 ASCII 相对路径 `bohrium/tmp/regression-2026-12-19/ppt-fixture/`（含 `work/slot_plan.json`、`output/check.json`、`output/inherit.json`、`output/content_map.json`、`template.pptx`、`output/presentation.pptx`、`work/workorder_report.json`）。分别用 `ppt-base` / `ppt-r1` 的 `make_result.py` 跑同一命令：

```powershell
D:\Python\python.exe bohrium\tmp\regression-2026-12-19\ppt-base\p2\ppt\scripts\make_result.py `
  --case-id selftest --deck ...\output\presentation.pptx --plan ...\work\slot_plan.json `
  --check ...\output\check.json --inherit ...\output\inherit.json `
  --content-map ...\output\content_map.json --template ...\template.pptx `
  --render ...\output\render.json --evidence-check ...\output\evcheck.json `
  --out bohrium\tmp\regression-2026-12-19\run-ppt-base-result3.json
```

> 2026-12-19 更正（lead 审核意见 §2）：原命令漏了 `--render ...\output\render.json` 与
> `--evidence-check ...\output\evcheck.json` 两个参数，照原命令跑会得到 `ppt-base=partial`。
> 补上后已复核：`ppt-base` → `status=ok, hard_failed=[]`；`ppt-r1` → `status=partial,
> hard_failed=["workorder_items_resolved"]`，与 §4.2 的 before/after 完全一致。
> R1 侧换 `ppt-r1` 包路径与对应输出文件即可。

R1 侧换包路径。两者 selftest 均 `status=pass`、8/8 stage、rc=0（`ppt-base-selftest.json` / `ppt-r1-selftest.json`），说明随包测试没有覆盖这条回归。

### 4.2 嫌疑点 P1（高）：`make_result` 自动发现 `workorder_report.json` 并把 `refused_by_policy` 当硬失败

- 位置：`scripts/make_result.py` 新增：
  - 未给 `--workorder-report` 时，自动在 plan 目录、当前目录找 `workorder_report.json`；
  - `wo_blocking_states = ("refused_by_policy", "unreadable")`；
  - `workorder_items_resolved` 为 `hard`，失败会进入 `hard_failed` 并把 status 从 `ok` 降为 `partial`；
  - 同时 `workorder_items_not_applicable` 是 info。
- 同一夹具、已有 `output/check.json` 与 `inherit.json` 全部通过；为把旧版其他硬检查补齐，在夹具里额外放 `output/evcheck.json`（`status=pass`）、`output/render.json`（`status=ok`）与一个占位 `dummy.pdf`（**合成测试输入，只用于让旧版走完 `ok` 分支，不代表真实渲染**）。

**before（ppt-base）**：
```json
{"status": "ok", "hard_failed": [],
 "exceptions": [{"item": "none", "reason": "未发现缺件、越界或未核验项", "impact": "none"}]}
```
**after（ppt-r1，同一夹具、同一参数、未显式给 --workorder-report）**：
```json
{"status": "partial", "hard_failed": ["workorder_items_resolved"],
 "exceptions": [
  {"item": "workorder:W03", "reason": "not_applicable: ..."},
  {"item": "workorder:W04", "reason": "refused_by_policy: 把字号压到不可读区间硬塞..."},
  {"item": "workorder:W05", "reason": "not_applicable: 工单指向第 999 页..."},
  {"item": "compliance check failed: numbers_traceable", "reason": "audit_numbers.py 未运行..."},
  {"item": "compliance check failed: render_pdf_reverified", "reason": "已产出 PDF 但 check_render.py 未运行..."}
 ]}
```
关键点：在旧版结果为 `ok` 的同一输入上，R1 仅因**自动读到了工单报告**、且把 `refused_by_policy` 视为硬违约，就把 status 变为 `partial`。题面/工单本来就包含“拒绝压字号”这类合法策略拒绝；把它当作失败会直接压低评分。并且 `workorder_report.json` 的自动发现会读到计划目录或 cwd 里遗留的报告，影响可重复性。

建议回滚/修复：
- 只有显式 `--workorder-report` 时才读取工单，或至少不要自动读 plan 目录/cwd 的残留文件；
- `refused_by_policy`/`unreadable` 不应作为 hard 失败；保留为 `exceptions` 并单列 info（若需要评分，让工单账本可见即可，不改变 `status`）；
- `not_applicable` 保持 info；`workorder_items_resolved` 降为 soft 或仅在显式报告且状态非法时硬失败。

### 4.3 嫌疑点 P2（中）：`validate_plan.py --case` 把 `slide_count` 从上限变成精确硬约束

- 位置：`scripts/validate_plan.py` 新增 `--case`：读 `slide_count`/`slides`/`num_slides`/`page_count`，`len(slides) != case_slide_count` 直接 `errors.append(...)`；`plan_assist.py` 也改为优先读 `slide_count`。
- 题面确实要求固定页数，这条本身有题面依据；但这是**改变已有行为**：旧版允许 `slides <= max_slides`，R1 若模型生成少一页/多一页会硬失败，进而使 build 链中断。若隐藏案例的 plan 页数与 `case.json` 差 1，旧的产出可交付，新产出直接 fail。
- 本地复现：把 selftest 夹具 `work/slot_plan.json` 截掉 1 页写成 `work/slot_plan_minus1.json`（4→3 页），并写 `work/case.json`（`slide_count=4`）；`ppt-base` 按旧命令跑（无 `--case`），`ppt-r1` 加 `--case work/case.json`：

  ```json
  // ppt-base: rc=0, status=pass, slides=3, errors=[]
  // ppt-r1:   rc=1, status=fail, slides=3,
  //   errors=["plan has 3 slides but case.json requires exactly 4 (slide_count is a fixed hard constraint)"]
  ```

  旧版只看 `deck.max_slides=4`，3 页会通过；R1 直接 fail。建议保留此检查（符合题面固定页数），但同时在 SKILL 提示模型先补页到精确页数；若 R1 掉分来自这里，可考虑将“少于固定页数”降为 soft、构建时自动补页，而不是直接硬失败。

### 4.4 其他 ppt 新检查的风险（尚无本地回归证据，列为观察项）

- `numbers_traceable`：`audit_numbers.py` 抽数字/化学式若误报，且 `numbers` 非空，`nsev=hard` 会拉低 status；旧版无此检查。建议检查 `audit_numbers` 的豁免/误报率，或在未有显式 `--numbers` 时保持 soft（当前已是 soft）。
- `render_pdf_reverified`：若 `check_render.py` 报未嵌入字体/页面外文字，`rsev=hard` 会使 `ok→partial`；老式 LibreOffice 导出的字体可能触发。该检查只在显式传 `--render-check` 时进入；若 SKILL 已强制跑，应先在真实 PDF 上核一遍误报。

### 4.5 ppt 结论

- 建议 **② 回滚嫌疑点、保留其余**：优先回滚/降级 `workorder_items_resolved` 的硬失败与自动发现逻辑（P1）；保留 `audit_numbers` / `check_render` / `--case` 的新能力，但把它们放在 soft 或显式开启，避免与旧版 `ok` 状态冲突。
- 本地证据已能产出 `ok → partial` 的状态翻转，且翻转唯一原因是 R1 新增工单硬检查，不是模型或隐藏输入；这是当前最像“R1 掉 3.33 分”的机制。
- 建议在下一版（或回滚提交）同时保留这次新增的账本/证据字段，但把“策略拒绝”从失败改为如实记录。

---

## 5. 建议的落点（供 T3 使用）

| 包 | 回滚/修复点 | 保留 |
|---|---|---|
| dataclean | `.txt` 宽松读入兜底；自动发现字典/工单解析失败不设 `present`、不 hard | R2 宽表、契约字段、单位/千分位、坏 JSON 记账、R20 规则 |
| ppt | `workorder_report` 仅显式读取；`refused_by_policy`/`unreadable` 不 hard、不改变 status；`workorder_items_resolved` 降 soft 或仅 info | `audit_numbers`、`check_render`、`--case` 精确页数（保留检查但避免静默失败）、R2 版式预算/占位符 |

> 这两处修复都是“收回 R1 改坏的已有行为”，不是新增答案；修复后应重跑各自 selftest、包体预检与 repo-sync 同步。

---

## 6. 2026-12-19 审核整改落实

按 `REVIEW-T1-T5-2026-12-19.md`：
- §4.1 复现命令已补 `--render` 与 `--evidence-check` 并复核（`ppt-base=ok` / `ppt-r1=partial`）。
- dataclean D1/D2 与 ppt P1/P1b/P2/P3/P4 已落到 R2 代码并推送 GitHub（`a29966f`）：dataclean 自检 **92/92**、包体 30/429,813 B；ppt 自检 **9/9 阶段 + 12/12 子检查**、包体 30/523,036 B；两包干跑 rc=0。
- 逐项改动、夹具复跑读数与干跑哈希见 `C-GROUP-RECHECK-2026-12-19.md`；待 lead 确认后再正式提交 C 组。
