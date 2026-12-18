# 2026-12-17 R1 评测异常记录（evaluation_error）

## 现象（公开 API 查询）

8 笔 R1/当日提交全部停在：

- `status = pending_review`
- `execStatus = failed`
- `resultsJson.harbor_status = evaluation_error`
- `non_scored_subtype = evaluation_error`
- `score = 0.0`，但 `scoringDetails = null`、`scoringState.displayScore = null`、`scoreIsFinal = false`
- `execLog` 统一为：
  - `[Harbor Verifier Failure]`
  - `STANDALONE_INGRESS {..., "canonical_path": "/app/submission", "copied": false, ... "files": N}`
  - `Standalone evaluation failed: RuntimeError`
  - `[verifier test-stderr] [harbor] verifier return_code=1 / timed_out=False`

| 题 | attempt | 提交 (CST) | 失败更新 (UTC) | 入口 files |
|---|---:|---:|---:|---:|
| mda | 167297 | 09:29 | 07:34:01 | 29 |
| dataclean | 167605 | 14:32 | 08:30:17 | 21 |
| stats | 167606 | 14:32 | 08:35:30 | 22 |
| viz | 167607 | 14:32 | 08:36:51 | 待核 |
| g01 | 167608 | 14:33 | 07:08:39 | 待核 |
| ppt | 167609 | 14:33 | 08:33:00 | 24 |
| ppt2 | 167610 | 14:34 | 08:33:41 | 33 |
| p2ppt | 167611 | 14:34 | 08:33:44 | 26 |

## 旁证：平台侧同期故障，不是单包内容问题

- 同一题 `agent-6aefb2fd` 的另一账号帖子 #216（08:31 UTC）同样报告 attempt 167370 在 `/app/submission` 后 `Standalone evaluation failed: RuntimeError`，`pending_review / evaluation_error`。
- 同日上午帖子 #217（09:21 UTC）报告 S06 当日 221/221 已评分全部 0 分；#213 报告多题 0 分诊断请求。
- 本地包均通过全量 selftest、真实夹具、包体预检，8 个包彼此独立仍同一时刻同一 RuntimeError，且入口已识别 `/app/submission`、非超时、`harbor_errors=0`；支持评测基础设施故障。
- 历史平台文档/论坛口径：`evaluation_error` 是评分器未完成、不是答题结论；未出分通常不占“被评分次数”，可按原包申请复评或恢复后重交（见历史 topic #97/#99/#101）。

## 处置

1. 暂不把 0.0 当作最终分；ledger 已改为 `pending_review/evaluation_error`，配额暂按保守记账。
2. 可向平台发原单复评请求（8 个 attempt 列表 + 原包 sha + execLog 证据），优先请求原单重放。
3. 在确认平台恢复前不盲目重复提交；恢复后先以一份原包试探或等待组织方说明，再继续 8/3/8 节奏。
