# EVIDENCE-GAIN（litwatch）

本文件只记录**本地可复验**的增益证据，不声称平台分数，不编造真实论文/真实数据库结果。本地对照基准由 `scripts/gain_compare.py` 在 `examples/minimal/input` 的合成夹具上运行（**示例数据，非官方题目材料**）；`tests/selftest.py` 另有独立两窗夹具用于功能断言。

## 1. 对照设计

- **base**：只做最朴素处理：按文件顺序读记录、按 DOI 精确去重、窗口内直接列出、不做快照/版本链/提醒抑制/回放。
- **skill**：`lw_prep.py → lw_scan.py → lw_check.py → lw_assemble.py → lw_replay.py` 全链路，含快照对照、版本链、延迟索引、提醒抑制与回放。
- 同一合成夹具、同一 Python 解释器（`D:\Python\python.exe -B`），记录墙钟时间与产物字段做对照；结果在 `evidence-gain/lw-gain.json`、`lw-base.json`、`lw-skill.json`。

## 2. 复验命令

```bash
python scripts/gain_compare.py --out-dir evidence-gain
```

## 3. 预期可验证增益点（由 selftest 断言）

| 能力 | 观测 | 断言位置 |
|---|---|---|
| 增量快照对照 | 第一窗 5 个新增 → 第二窗仅 3 个窗口内新增（含缺作者项），延迟项单列 | `selftest.py` `window2_new_in_window_only` |
| 预印本→发表合并 | 跨窗口把上一快照 arXiv 版本与本窗 DOI 版本合并成 2 版本链 | `preprint_published_merged` |
| 去重 | 同一 DOI 两来源合并，`duplicate_records` 记录 2 条来源 | `duplicate_records_merged` |
| 提醒抑制与幂等 | 延迟索引不进提醒；已投递 alert key 重放进入 `suppressed` | `alerts_rules_and_suppression`、`already_delivered_alert_suppressed_idempotent` |
| 失败恢复可追踪 | 窗口缺失 → `scan fail` → 修复 → `recovered` 记录 | `failure_then_recovery_recorded` |
| 回放 | 输入哈希一致且重跑 `delta.json` 完全一致 | `pipeline2_lw_replay.py_rc0` |

## 4. 边界

- 基准是本地合成夹具，**不是真实数据库样本量/时延基准**；不把本地 wall time 当平台分数。
- 不声称实时远端覆盖、全域新颖性、引用次数；只覆盖输入记录/快照的增量一致性。
- 本地基准文件只作可复验证据，`result.json` 中对应字段明确 `platform_score_claimed=false`。
