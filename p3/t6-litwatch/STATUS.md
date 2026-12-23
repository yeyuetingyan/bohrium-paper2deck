# STATUS（litwatch W4-C）

- 包路径：`bohrium/p3/t6-litwatch`
- 版本：`1.0-2026-12-23`
- 状态：作者自检通过（待独立盲验与 lead 复核）；**未提交**。
- 本地自检：`tests/selftest.py` rc=0，32 项断言（以最终运行读数为准）。
- 硬检查：14 项（`lw_check.py`），含 17 个逐字中文评分字段与轨迹恢复校验。
- 包体：**26 文件，总 154,861 B，最大单文件 32,981 B（scripts/lw_scan.py）**；无二进制/`__pycache__`/符号链接。
- 交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 公开链接：`GITHUB_URL.txt` 已写首行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`；远程仓库尚无 t6 目录，待 lead 用 `repo-sync` 同步推送，当前**未验证远端可访问**。
- 未验证/限制：
  - 无实时远端检索覆盖、无全域新颖性、无引用次数；
  - 平台真实题目材料上的表现未验证（只用了自造两窗夹具）；
  - 远端 GitHub URL 可达性未验证；
  - 提交/干跑未执行（提交权只在 lead）。
- 下一步：独立子代理盲验（另写 `bohrium/status/BLIND-W4C-litwatch-2026-12-23.md`），lead 复核后决定是否提交。
