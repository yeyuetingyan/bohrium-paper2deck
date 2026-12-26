# STATUS（litwatch T6-v5）

- 包路径：`bohrium/p3/t6-litwatch`
- 版本：`1.5-2026-12-26`
- 状态：作者自检通过（待独立盲验与 lead 复核）；**未提交**。
- 本地自检：`tests/selftest.py` rc=0，49 项断言（以最终运行读数为准）。
- 硬检查：14 项（`lw_check.py`），含 17 个逐字中文评分字段、轨迹恢复校验；`output_contract` 镜像由 `selftest.py` 断言与 `contract.unresolved` 诚实列出。
- 包体：**31 文件，总 226,199 B，最大单文件 45,198 B（scripts/lw_scan.py）**；无二进制/`__pycache__`/符号链接。
- 本波改动（T6-v5，单假设：补题面点名但包内缺失的三样东西）：
  1. `result.json` 顶层新增 `selection_basis`（query/scope/sources/criteria/ranking_rule/candidates，每个候选含 relevance_reason、filter_reason、rank、score、included，入选与排除全覆盖）与 `omissions`（空窗口、无结果、来源未覆盖、权限失败、接口失败五类，均含 where/what/why/impact）；
  2. 多窗口回溯（catch-up）与 `window_coverage`：prior_snapshot 窗口终点早于本次 window.start 的断档拆成连续子窗（W1 已有→W2… 断档→当前窗），逐窗统计 new/delayed_index 并证明边界连续；每条新增/更新带 `window_id`；无断档时 `window_coverage` 只有当前一段；既有 14 项检查与 v4 零参数/自读/自愈/必填字段/3 行 stdout 全部保留；
  3. 自检 45→49：新增 selection_basis/omissions 完整性、断档夹具 W1→W2→W3、catch-up 新增 window_id 与检查通过、删 omissions 负向注入指名。
- 交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 公开链接：`GITHUB_URL.txt` 已写首行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`；待 lead 用 `repo-sync` 同步推送，当前**未验证远端可访问**。
- 未验证/限制：
  - 无实时远端检索覆盖、无全域新颖性、无引用次数；
  - 平台真实题目材料/官方 DeepSeek Harness 上的表现未验证（本地合成夹具）；
  - 远端 GitHub URL 可达性未验证；
  - 提交/干跑未执行（提交权只在 lead）。
- 下一步：独立子代理盲验（另写 `bohrium/status/BLIND-T6-v5-2026-12-26.md`），lead 复核后决定是否提交 T6 最后一笔。
