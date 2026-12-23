---
name: litwatch
description: 最新文献发现与追踪。用订阅配置、时间窗、去重键、上一快照、版本链、提醒抑制与回放记录，产出可核验的新增清单；仅覆盖输入材料中的本地响应与快照，不声称实时远端检索或全域新颖性。
---

# 最新文献发现与追踪（litwatch）

## 适用条件

- 输入是**本地响应/快照**：`/input` 下有 `subscription.json`（或 `case.json` 里的 subscription/window/query）、若干文献记录（JSON / JSONL / CSV / TSV，支持 Crossref `message.items` 与 Europe PMC `resultList.result`）以及可选的 `prior_snapshot.json` / `snapshot_prev.json`。
- 任务要求把“订阅配置—按时间窗检索—与上一次快照比对—产出新增清单—按规则提醒”做成可回放的闭环。
- 需要处理 DOI / arXiv / 标题+年份+作者去重、预印本→正式发表版本链、窗口边界、延迟入库、撤稿/更正、提醒抑制与幂等。
- 不适用于：没有本地材料却要求实时抓取远端数据库、要求给出全域新颖性结论、要求补造缺失元数据/全文/引用次数。

## 工作流（在容器内 `/app` 下执行）

```bash
python scripts/lw_prep.py --input /input --work /app/work
# 阅读 task.md 与 materials，按需填写/修正 work/subscription.json
python scripts/lw_scan.py --work /app/work
python scripts/lw_check.py --work /app/work
python scripts/lw_assemble.py --input /input --work /app/work --out /app/output
python scripts/lw_replay.py --input /input --work /app/work --out /app/output
```

1. `lw_prep.py`：盘点 `/input`，解析记录到 `work/records.json`，载入/生成 `work/subscription.json` 与 `work/snapshot_prev.json`，写 `work/library.json`。
2. Agent 只需在 `subscription.json` 缺字段时按题面补 `subscription_id/topic/query/window/sources/dedupe/alerts`；不要改材料原始文件。
3. `lw_scan.py`：按 DOI、arXiv、标题+年份+一作、`related_doi/preprint_of` 合并记录与版本；对照上一快照分类 `new/delayed_index/update/retraction/correction/unchanged`；生成提醒、抑制与 `snapshot_next`；写 `work/delta.json`（内嵌 `scoring_contract`）。
4. `lw_check.py`：14 项独立硬检查，失败时在 stdout 用 `FAIL <check> :: ...` 指名；写 `work/checks.json`。
5. `lw_assemble.py`：输出 `result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（`replay_verification.json` 由 replay 追加）。
6. `lw_replay.py`：校验输入哈希、subscription/records 哈希，并在临时目录重跑 `lw_scan.py` 逐字节比较 `delta.json`；写 `replay_verification.json`。

## 判定与字段约定

- **新增**只收 `[start,end]`（UTC，含边界）内首次出现的作品；`published_date < start` 但 `imported_at` 在窗口内的记录只进 `newly_indexed`，不冒充新增。
- **去重键**：规范化 DOI、arXiv base id、`title_norm+year+first_author`；`related_doi/preprint_of` 强制合并；同一内容在多来源出现合并为一个 version，但保留全部 `source_records` 定位。
- **版本链**：同一作品保留所有版本（含上一快照带来的预印本版本），`merge_relation=preprint_to_published` 时至少有一个 arXiv 版本和一个 DOI 版本。
- **提醒**：`alert_key = sha256(subscription_id|window.end|work_id|type|sorted(version_hashes))`；上一快照 `delivered_alert_keys` 里的键再次出现必须进入 `suppressed` 且 `reason=already_delivered_idempotent`；延迟入库默认抑制。
- **缺口**：缺作者/期刊/日期只写 `missing_metadata/missing_date`，不补造；冲突写 `conflicts`；无法解析的文件写 `failures`。
- `result.json.scoring_contract.fields` 用题面评分表的**逐字中文名词**（17 个：任务完成度…公开作品链接），每项含 `value/evidence_locator/assertion/status`。

## 异常处理

- **空窗口/无记录**：不崩溃，`new_items=[]`，`failures` 记录 `no_records_parsed`，`recoveries` 记录 `empty_window_explicit`；报告说明“空结果不等于全域无新论文”。
- **缺 subscription/window/query**：`lw_scan.py` 仍写 `delta.json` 并记录 `errors` 与 `trace` 失败；`lw_check.py` 硬失败指名 `subscription_config`/`window_continuous`；补全后重跑会追加 `status=recovered` 记录。
- **延迟入库/时区/边界**：所有时间解析为 UTC；`window` 含首尾；`published` 早于窗口但 `imported_at` 在窗口内单列 `newly_indexed`。
- **重复/冲突/缺失元数据**：重复合并且 `duplicate_records` 记明细；同作品标题冲突或预印本/发表日差异写 `conflicts`；缺字段写 `missing_metadata`，不补造。
- **撤稿/更正**：状态从 active 变 `retracted/correction` 时进 `retractions/corrections` 并触发对应提醒（若启用）。
- **不可解析文件**：进 `failures` 与 `library.unsupported`，不会伪造记录；输出状态降为 `partial`。
- **回放不一致**：`lw_replay.py` 返回 1 并输出 `problems`（`input_hash_mismatch` / `delta_not_deterministic`）。

## 边界

仅基于输入材料中的记录、订阅与上一快照做增量比对；不联网、不声称实时远端覆盖、引用次数或全域新颖性；不补造缺失全文或元数据。最小示例在 `examples/minimal/`，已明确标注为示例数据（非官方题目材料）。
