# 任务 · mda 边界修正并重交一次（2026-12-19）

**派给**：波尔 agent
**验证方**：lead（大肥鱼）
**依据**：`mda-REGRESSION-2026-12-19.md` §5.3（已复核通过）
**额度**：mda 剩 2 次；**改完先报读数，等 lead 复核通过后再交一笔**

---

## 0. 口径（先立规矩，免得话说满）

- 这次改的是**两条边界回归 + 一个字段漏出**，**不是**"解释 −6.67 的修复"。
- 三类 UCI 正常路径上 R1/R2 的核心产物逐字节相同 ⇒ **不许宣称"重交必涨"**。
- 可以说的只有：**"修完整边界事故，让隐藏案例不会因为这两条而白掉状态。"**
- 榜面保 78（榜单取历史最高），所以这一笔**下界无损、上界是单题前 5**。

---

## 1. 三处改动（照 §5.3，逐条落地）

### 改① `scripts/mda_case.py` · `_extract_datasets()`（L182-189）
**问题**：显式声明（`case.json`）的数据文件也被 `mda_io.is_documentation_file()` 跳过；
文件名含 `task/notes/meta/schema/…` 任一 token 就跳过 ⇒ `status=ok → blocked`。
（`mda_io.py:36` 注释写"显式声明的路径仍按声明读取"，与调用方行为不一致。）

**改法**：**显式声明的路径不再走 `is_documentation_file()` 跳过**。
只保留两类跳过：① `meta_names`（`case.json`/`task.md`）② 目录自动发现（`discover_inputs`）的文档文件。
若担心声明了真正的 readme：可在记录里标 `declared_doc_name=True` 但**不阻断读取**，或仅在"扩展名非数据扩展名"时跳过。

**为什么无副作用**：UCI 正常文件名不含文档 token，路径不变；自动发现的过滤仍由 `mda_io.discover_inputs()` 负责；只把 R1 本来能读的被声明数据恢复回来。

**回归**：新增 `declared_docname` 用例（R1/R2 对照） ⇒ 期望 `status=ok`、150 行、verify 通过；
保留现有 `E29`（readme/notes 跳过）仍通过。

### 改② 把"快照未产出/未核"与"快照哈希不一致"分开（对齐 P5/P6/P7 语义）
**位置**：`scripts/mda_manifest.py:55-104` · `scripts/mda_guard.py:45` · `scripts/mda_verify.py:430-465` · `scripts/run_analysis.py:950-967`

**问题**：`mda_verify.py:459` 的 `bool(snaps) and not bad_snaps` 把
"快照列表为空 / 目录没建成 / 不可读" 与 "快照存在但哈希不符" **合并成同一个 hard fail**；
`mda_guard.py:45` 又把 `input_snapshot_failed` 定为 **degrading** ⇒ 环境问题直接把 `ok` 拉成 `partial`。

**改法**：
- `snapshot_inputs()` 区分「目录/权限不可用（**没有**产生快照记录）」与「已复制但哈希/源不符（**真实失败**）」；
- 前者在 result 根层写 `raw_snapshot.verification="not_verified"` / `note="快照未核（soft）"`，
  guard 用 informational/soft（或单列 `input_snapshot_unavailable`），**不要直接 degrading**；
- `mda_verify` V8 在"快照列表为空 / 全部 error"时返回 `skip/unknown`，**不参与 `verify.ok=false`**；
  只有"快照文件存在但 sha 与记录不符"或"manifest 声称 `matches_source` 而实际不成立"才 fail；
- 若担心题面要求"快照必须存在"：把缺快照在 `result.uncertainty` 里**明示**，但不把整份分析降 `partial`。

**为什么无副作用**：正常案例仍走 pass 分支；真篡改仍 hard fail。

**回归**：`snapshot_dir_collision` 期望由 `partial` 改为 **`ok` + `raw_snapshot.verification=not_verified`**；
保留 `snapshot_tamper` 期望 `partial + V8 fail`；同步 README/SKILL 自检计数。

### 改③ 两个小洞（顺手补，无副作用）
1. `run_analysis.py:983-987` 构造 `figures_rel` 时补 `"role": ch.get("role")`
   —— `mda_viz.select_charts()` 已写 `role`，但没进 `result.json.figures[]`（normal_iris 10 张图 role 全为 None）。**不改任何数值/状态**，只让"图表选型"证据可被评审读到。
2. `mda_verify` V8 增加交叉核对：`manifest.inputs[].sha256 == snapshot_sha256`
   （或对可读源重算）⇒ 关闭 `source_change_probe` 的**假绿**；只在真不一致时 fail。

---

## 2. 交付与验收（改完先报，不要直接交）

```
1. tests/selftest.py 读数（≥55，rc=0）+ 新增/变更的断言名
2. 包体预检：文件数 / 总字节 / 最大单文件 / 无 __pycache__ 无二进制无软链
3. repo-sync 逐文件 MD5 一致 + 已推 GitHub（给 commit）
4. 干跑 --dry-run 一次：rc + bundle_bytes + bundle_sha256（不消耗额度）
5. 三处改动各自的 before/after 证据（尤其 `declared_docname` 与 `snapshot_dir_collision` 的
   R1 版 vs 改后版对照，给 rc/status/failed_hard）
6. 一句话"这一版比 170492 强在哪，且为什么是可被评分的强"——按 §0 口径写，不许说必涨
```

**报完等 lead 复核。复核通过才交这一笔。交完给 attempt id + `contest_upload_quota`，更新 ledger。**

## 3. 我（lead）会怎么验

| 验什么 | 怎么验 |
|---|---|
| 自检读数 | 我自己重跑 `tests/selftest.py` |
| 包体 | 我自己数文件/字节/查 `__pycache__` |
| 改①② | **我自己构造夹具复现**：`declared_docname`（改前 blocked / 改后 ok）、`snapshot_dir_collision`（改前 partial / 改后 ok）、`snapshot_tamper`（仍 partial） |
| 正常路径没被改坏 | `normal_iris` / `normal_wine` / `normal_concrete` 的 `statistics`、`cleaned.csv` 哈希必须与 170492 版**逐个相同**（除了新增字段/图数） |
| 改③ | 我自己看 `result.json.figures[].role` 是否真有值；`source_change` 探针是否已不再假绿 |
| 结论口径 | 有没有偷偷把"防边界事故"写成"必涨" |
