# STATUS（litwatch T6-v2）

- 包路径：`bohrium/p3/t6-litwatch`
- 版本：`1.1-2026-12-24`
- 状态：作者自检通过（待独立盲验与 lead 复核）；**未提交**。
- 本地自检：`tests/selftest.py` rc=0，37 项断言（以最终运行读数为准）。
- 硬检查：14 项（`lw_check.py`），含 17 个逐字中文评分字段、轨迹恢复校验；`output_contract` 镜像由 `selftest.py` 断言与 `contract.unresolved` 诚实列出。
- 包体：**30 文件，总 178,051 B，最大单文件 34,832 B（scripts/lw_scan.py）**；无二进制/`__pycache__`/符号链接。
- 本波改动（T6-v2）：
  1. `SKILL.md` 工作流改为 `/skills/weekly-skill` 绝对路径（`SK=/skills/weekly-skill`，先 `ls` 确认）；先读 `/input/case.json`、`/input/task.md` 与可选 `environment/resources.yaml`，不假设 `subscription.json` 存在；
  2. `lw_prep.py` 支持只有 `case.json` 的输入；`lw_assemble.py` 镜像 `case.json` 声明的 `output_contract` 字段并写 `contract.unresolved`；自检新增 case.json-only 夹具、镜像断言与快照跨窗携带断言（32→37）；
  3. `SKILL.md`/`SUBMISSION.md` 新增「与现有订阅提醒服务的边界」；新增 `templates/`（订阅模板、去重键规则表、快照样本、README，均标示例）；
  4. 盲验后修复：`snapshot_next` 携带本窗未返回的旧快照作品；`lw_check` 校验 prior snapshot 哈希（当前文件与 prep 时点）与快照携带版本；跨窗合并补记预印本/发表日期差异 `conflicts`；文档对齐（alert_key 公式、基准夹具位置、示例状态、字节数）。
- 交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 公开链接：`GITHUB_URL.txt` 已写首行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`；远程仓库尚无 t6 目录，待 lead 用 `repo-sync` 同步推送，当前**未验证远端可访问**。
- 未验证/限制：
  - 无实时远端检索覆盖、无全域新颖性、无引用次数；
  - 平台真实题目材料上的表现未验证（只用了自造两窗夹具与 case.json-only 夹具）；
  - 远端 GitHub URL 可达性未验证；
  - 提交/干跑未执行（提交权只在 lead）。
- 下一步：独立子代理盲验（另写 `bohrium/status/BLIND-T6-v2-2026-12-24.md`），lead 复核后决定是否提交。
