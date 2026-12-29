# STATUS（t7-docclass · W5-A 文献与资料自动分类）

- 挑战 id：`challenge-666fefb0`
- 包路径：`bohrium/p3/t7-docclass`
- 版本：`1.1-2026-12-28`
- 状态：已按 `TASK-P3-WAVE5-REVISION-ADDENDUM-2026-12-28.md` 增加“先接工单，再干活”：解析 `case.json`/`task.md` 工单，输出 `workorder_completion`（done/partial/not_done + evidence）；支持别名合并、行政版本备注保留、本地检索、删除恢复与索引重建；空/损坏文件诚实 partial。独立盲验 rev2 与复盲 rev2B 已完成（`bohrium/status/BLIND-W5-REV2-2026-12-28.md`、`BLIND-W5-REV2B-2026-12-29.md`），其发现均已修（检索定位/摘录、evidence 枚举与产物/条目锚点校验、先执行工单等）；**未提交**。
- 自检：`tests/selftest.py` → **45/45，rc=0**（含 9 文档工单夹具、负向删除 evidence/伪造锚点/伪造条目指名、幂等、空输入、零参数、包体预检）。
- 包体：**15 文件 / 190121 B / 最大 84948 B（scripts/workorder.py）**；无二进制/`__pycache__`/符号链接。
- 交付：`SKILL.md`、`README.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`scripts/`（common/workorder/engine/run_all）、`tests/selftest.py`、`examples/minimal/`（显式示例）。
- 公开链接：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t7-docclass`（待 lead 同步，未验证远端）。
- 未验证：平台真实固定案例/官方 Harness、真实 PDF/Zotero/权限环境、远端 URL；未提交/未 dry-run。
- 下一步：lead 复核发布并提交第 2 笔（复盲报告已落盘，产品无需再改）。
