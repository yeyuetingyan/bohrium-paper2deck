---
name: litwatch
description: 最新文献发现与追踪。用订阅配置、时间窗、去重键、上一快照、版本链、提醒抑制与回放记录，产出可核验的新增清单；仅覆盖输入材料中的本地响应与快照，不声称实时远端检索或全域新颖性。
---

# 最新文献发现与追踪（litwatch）

## 适用条件

- 运行输入以 `/input/case.json` 与 `/input/task.md` 为入口；材料/记录/工件按题面提供（JSON / JSONL / CSV / TSV，支持 Crossref `message.items` 与 Europe PMC `resultList.result`）。`subscription.json`、`prior_snapshot.json` 可能存在，也可能只存在于 `case.json` 的 `subscription`/`window`/`query` 字段中，**不假设独立 `subscription.json` 一定存在**。
- 若存在 `/input/environment/resources.yaml`（或 `environment/resources.yaml`），先读它确认预装工具与提供资源。
- 任务要求把“订阅配置—按时间窗检索—与上一次快照比对—产出新增清单—按规则提醒”做成可回放的闭环，并保留来源快照、去重键、提醒投递与不确定性记录。
- 需要处理 DOI / arXiv / 标题+年份+作者去重、预印本→正式发表版本链、窗口边界、延迟入库、撤稿/更正、提醒抑制与幂等，以及缺失元数据/来源改版/空窗口。
- 不适用于：没有本地材料却要求实时抓取远端数据库、要求给出全域新颖性结论、要求补造缺失元数据/全文/引用次数。

## 工作流（Skill 安装在 `/skills/weekly-skill`）

1. **先读输入**：读 `/input/case.json` 与 `/input/task.md`；若存在 `environment/resources.yaml` 一并读取；查看 `/input` 下实际材料（不要按文件名猜内容）。
2. **执行流水线**（安装位置若不同，先 `ls /skills/weekly-skill/scripts` 确认路径）：

```bash
SK=/skills/weekly-skill
python $SK/scripts/lw_prep.py    --input /input --work /app/work
# 阅读 case.json/task.md 与 work/subscription.json；缺字段时按题面补全 work/subscription.json
python $SK/scripts/lw_scan.py    --work /app/work
python $SK/scripts/lw_check.py   --work /app/work
python $SK/scripts/lw_assemble.py --input /input --work /app/work --out /app/output
python $SK/scripts/lw_replay.py   --input /input --work /app/work --out /app/output
```

3. `lw_prep.py`：盘点 `/input`，解析记录到 `work/records.json`，载入/生成 `work/subscription.json` 与 `work/snapshot_prev.json`，写 `work/library.json`；支持**只有 `case.json`** 的输入形态（无独立 `subscription.json`/记录时也正常生成工作文件）。
4. Agent 在 `subscription.json` 缺字段时按题面补 `subscription_id/topic/query/window/sources/dedupe/alerts`；不要改材料原始文件。`templates/subscription.template.json` 可作字段参考（示例模板）。
5. `lw_scan.py`：按 DOI、arXiv、标题+年份+一作、`related_doi/preprint_of` 合并记录与版本；对照上一快照分类 `new/delayed_index/update/retraction/correction/unchanged`；生成提醒、抑制与 `snapshot_next`；写 `work/delta.json`（内嵌 `scoring_contract`）。
6. `lw_check.py`：14 项独立硬检查，失败时在 stdout 用 `FAIL <check> :: ...` 指名；写 `work/checks.json`。
7. `lw_assemble.py`：输出 `result.json`（带 `case_id`、`output_contract` 声明的全部字段及 `contract.unresolved` 诚实标记）、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（`replay_verification.json` 由 replay 追加）。
8. `lw_replay.py`：校验输入哈希、subscription/records 哈希，并在临时目录重跑 `lw_scan.py` 逐字节比较 `delta.json`；写 `replay_verification.json`。

## 判定与字段约定

- **新增**只收 `[start,end]`（UTC，含边界）内首次出现的作品；`published_date < start` 但 `imported_at` 在窗口内的记录只进 `newly_indexed`，不冒充新增。
- **去重键**：规范化 DOI、arXiv base id、`title_norm+year+first_author`；`related_doi/preprint_of` 强制合并；同一内容在多来源出现合并为一个 version，但保留全部 `source_records` 定位。规则表见 `templates/dedupe_keys.md`。
- **版本链**：同一作品保留所有版本（含上一快照带来的预印本版本），`merge_relation=preprint_to_published` 时至少有一个 arXiv 版本和一个 DOI 版本。
- **提醒**：`alert_key = sha256(subscription_id|window.end|work_id|type|sorted(new_version_hashes or version_hashes))`（首次出现时取该版本集合，更新时取新增版本集合）；上一快照 `delivered_alert_keys` 里的键再次出现必须进入 `suppressed` 且 `reason=already_delivered_idempotent`；延迟入库默认抑制。
- **缺口**：缺作者/期刊/日期只写 `missing_metadata/missing_date`，不补造；冲突写 `conflicts`；无法解析的文件写 `failures`。
- `result.json.scoring_contract.fields` 用题面评分表的**逐字中文名词**（17 个：任务完成度…公开作品链接），每项含 `value/evidence_locator/assertion/status`。
- `result.json.contract` 记录 `output_contract` 声明字段、镜像结果与未解析字段（不伪造值）。

## 与现有订阅提醒服务的边界

现有 RSS、期刊 alert、PubMed/Scholar alert 主要做关键词命中或新条目通知，通常不保留跨窗口的本地快照与已投递键，也不把预印本、正式发表、修订、撤稿/更正合并为同一作品的版本链；重复运行或来源延迟入库时容易重复提醒或误报。本 Skill 的边界与价值是：

- 本地确定性增量：`snapshot_prev → snapshot_next` 与 `delivered_alert_keys` 保证同窗口/同快照重复运行幂等，已投递提醒键不二次推送；
- 版本链与状态：同一作品合并 arXiv 与 DOI 版本，区分 `preprint_to_published`、`version_update`、`retraction`、`correction`；
- 时间窗诚实性：延迟入库单列 `newly_indexed`，窗外记录不混入新增；
- 可回放证据：输入哈希、窗口、查询式、去重键、提醒策略、回放命令与 `trace` 全部落盘，便于独立复核；
- 轻量可复用：纯标准库脚本 + `templates/` 订阅模板/去重规则/快照样本，可直接复用。

同时明确不声称：实时远端覆盖、全域新颖性、引用次数或替代领域专家判断；本 Skill 只处理输入材料中的本地响应与快照。

## 异常处理

- **空窗口/无记录/只有 case.json**：不崩溃，`new_items=[]`，`failures` 记录 `no_records_parsed`，`recoveries` 记录 `empty_window_explicit`；报告说明“空结果不等于全域无新论文”；若 `case.json` 未提供 window/query，按 `subscription_config` 硬失败提示补全后重跑。
- **缺 subscription/window/query**：`lw_scan.py` 仍写 `delta.json` 并记录 `errors` 与 `trace` 失败；`lw_check.py` 硬失败指名 `subscription_config`/`window_continuous`；补全后重跑会追加 `status=recovered` 记录。
- **延迟入库/时区/边界**：所有时间解析为 UTC；`window` 含首尾；`published` 早于窗口但 `imported_at` 在窗口内单列 `newly_indexed`。
- **重复/冲突/缺失元数据**：重复合并且 `duplicate_records` 记明细；同作品标题冲突或预印本/发表日差异写 `conflicts`；缺字段写 `missing_metadata`，不补造。
- **撤稿/更正**：状态从 active 变 `retracted/correction` 时进 `retractions/corrections` 并触发对应提醒（若启用）。
- **不可解析文件**：进 `failures` 与 `library.unsupported`，不会伪造记录；输出状态降为 `partial`。
- **回放不一致**：`lw_replay.py` 返回 1 并输出 `problems`（`input_hash_mismatch` / `delta_not_deterministic`）。

## 边界

仅基于输入材料中的记录、订阅与上一快照做增量比对；不联网、不声称实时远端覆盖、引用次数或全域新颖性；不补造缺失全文或元数据。最小示例在 `examples/minimal/`，模板在 `templates/`，均已明确标注为示例数据（非官方题目材料）。
