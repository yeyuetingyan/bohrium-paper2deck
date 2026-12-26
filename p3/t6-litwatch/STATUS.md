# STATUS（litwatch T6-v3）

- 包路径：`bohrium/p3/t6-litwatch`
- 版本：`1.3-2026-12-25`
- 状态：作者自检通过（待独立盲验与 lead 复核）；**未提交**。
- 本地自检：`tests/selftest.py` rc=0，41 项断言（以最终运行读数为准）。
- 硬检查：14 项（`lw_check.py`），含 17 个逐字中文评分字段、轨迹恢复校验；`output_contract` 镜像由 `selftest.py` 断言与 `contract.unresolved` 诚实列出。
- 包体：**31 文件，总 194,173 B，最大单文件 35,441 B（scripts/lw_scan.py）**；无二进制/`__pycache__`/符号链接。
- 本波改动（T6-v3，单假设：官方 Agent 预算友好）：
  1. 新增单入口 `scripts/run_all.py`：内部执行 `lw_prep → lw_scan → lw_check → lw_assemble → lw_replay`；任一阶段失败不抛栈，记录失败原因并尽量写出 `/app/output`；stdout ≤6 行（`status/new_items/updates/retractions/outputs`，失败另加一行 `FAIL ...` 最多 3 条）；成功/部分成功 rc=0，什么也写不出才非 0；
  2. `SKILL.md` 工作流改为官方四步（读 `case.json`/`task.md`/可选 resources → 跑 `run_all.py` 一条命令 → 检查 `result.json` → 按 FAIL 补 `work/subscription.json` 后重跑）；旧 5 个脚本保留排障；
  3. `result.json` 根上补题面三项逐字字段：`检索结果`（候选文献/排序筛选结果/元数据/来源定位）、`证据记录`（查询/筛选或追踪依据）、`状态说明`（status/空结果/冲突/权限或接口异常/已完成/未完成/不补造文献），保留 `case_id` 与全部 `output_contract` 字段；
  4. 自检 37→41：新增 `run_all.py` 一条命令产出与必填字段、stdout ≤6 行、case.json-only 下 run_all rc0 且 status 诚实、失败阶段不抛栈且仍写 result。
- 交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 公开链接：`GITHUB_URL.txt` 已写首行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`；待 lead 用 `repo-sync` 同步推送，当前**未验证远端可访问**。
- 未验证/限制：
  - 无实时远端检索覆盖、无全域新颖性、无引用次数；
  - 平台真实题目材料/官方 DeepSeek Harness 上的表现未验证（本地合成夹具）；
  - 远端 GitHub URL 可达性未验证；
  - 提交/干跑未执行（提交权只在 lead）。
- 下一步：独立子代理盲验（另写 `bohrium/status/BLIND-T6-v3-2026-12-25.md`），lead 复核后决定是否提交第 3 笔。
