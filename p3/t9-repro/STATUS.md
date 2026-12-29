# STATUS（t9-repro · W5-C 论文复现与方法验证）

- 挑战 id：`challenge-da62e8d4`
- 包路径：`bohrium/p3/t9-repro`
- 版本：`1.1-2026-12-28`
- 状态：已按 `TASK-P3-WAVE5-REVISION-ADDENDUM-2026-12-28.md` 增加“先接工单，再干活”：解析 `case.json`/`task.md` 工单，输出 `workorder_completion`（done/partial/not_done + evidence）；有工单资料库时执行别名合并、行政版本备注保留、本地检索、删除恢复与索引重建；空/损坏文件诚实 partial。原有候选实际运行/容差比较/差异归因保留。独立盲验 rev2 与复盲 rev2B 已完成（`bohrium/status/BLIND-W5-REV2-2026-12-28.md`、`BLIND-W5-REV2B-2026-12-29.md`），其发现均已修（metadata 不污染数据统计、检索定位/摘录、evidence 枚举与锚点校验、先执行工单等）；**未提交**。
- 自检：`tests/selftest.py` → **50/50，rc=0**（含 9 文档工单夹具、负向删除 evidence/伪造锚点/伪造条目指名、幂等、空输入、零参数、包体预检）。
- 包体：**16 文件 / 182069 B / 最大 84948 B（scripts/workorder.py）**；无二进制/`__pycache__`/符号链接。
- 交付：`SKILL.md`、`README.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`scripts/`（common/workorder/engine/run_all）、`tests/selftest.py`、`examples/minimal/`（显式示例）。
- 公开链接：`https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t9-repro`（待 lead 同步，未验证远端）。
- 未验证：平台真实固定案例/官方 Harness、外部网络/原始仓库、GPU/第三方依赖环境、远端 URL；未提交/未 dry-run。
- 下一步：lead 复核发布并提交第 2 笔（复盲报告已落盘，产品无需再改）。
