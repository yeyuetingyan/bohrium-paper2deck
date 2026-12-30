# STATUS（t7-docclass · W5-A 文献与资料自动分类）

- 挑战 id：`challenge-666fefb0`
- 包路径：`bohrium/p3/t7-docclass`
- 版本：`1.2-2026-12-30`
- 状态：按 `TASK-P3-WAVE5-REV3-2026-12-30.md` 落地六条高分共性：`result.json.corpus_digest` + `corpus_digest.json`、六维 `manifest.json`（含 `perm_octal`）、独立 `scripts/verify_library.py` + `verify_report.json`、`--answer-file answer.md`、`contract_fields` 合并汇总、`quality_scorecard`；保留 `workorder_completion` 与边界诚实。作者自检通过；rev3 独立盲验与复盲 rev3B 已完成（`bohrium/status/BLIND-W5-REV3-2026-12-30.md`、`BLIND-W5-REV3B-2026-12-30.md`），发现已修（manifest n_unique_sha、digest 自哈希复核、scorecard n_copied 等）；**未提交**。
- 自检：`tests/selftest.py` → **55/55，rc=0**（含 9 文档工单夹具、负向注入、六维 manifest、corpus digest、verify 重算与篡改 sha/自哈希失败、answer-file、contract_fields、quality_scorecard、幂等、空输入、零参数、包体预检）。
- 包体：**16 文件 / 220326 B / 最大 84948 B（scripts/workorder.py）**；无二进制/`__pycache__`/符号链接。
- 交付：`SKILL.md`、`README.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`scripts/`（common/workorder/engine/run_all/verify_library）、`tests/selftest.py`、`examples/minimal/`（显式示例）。
- 公开链接：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t7-docclass`（待 lead 同步，未验证远端）。
- 未验证：平台真实固定案例/官方 Harness、真实 PDF/Zotero/权限环境、远端 URL；未提交/未 dry-run。
- 下一步：lead 复核发布并提交第 3 笔（rev3/rev3B 盲验报告已落盘）。
