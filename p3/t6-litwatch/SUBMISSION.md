# SUBMISSION（litwatch）

## 1. 好任务：题面要什么，产物就交什么

- 评分表评分维度的每一个名词逐字落成 `result.json.scoring_contract.fields` 的 17 个中文字段；缺字段或篡改值都会被 `lw_check.py` 的 `scoring_contract_fields` 指名失败。
- 任务闭环“订阅配置—按时间窗检索—与上一次快照比对—产出新增清单—按规则提醒”落成 `closed_loop` 六步（含“提醒投递记录”），`closed_loop_complete` 检查标签逐字一致。
- 轨迹：`result.json.trace` 与 `trace.jsonl` 每步映射到产物和 `work:`/`out:` 定位；单元测试包含真实失败→修复→重跑恢复记录（`failure_then_recovery_recorded`）。

## 2. 好作品：可运行、可检查、可回放、边界诚实

- 8 件交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 14 项独立硬检查覆盖订阅、窗口连续性、来源可追、元数据、去重、版本链、提醒抑制、快照、回放、缺失/冲突、闭环、评分契约、轨迹。
- 显式不声称：实时远端覆盖、全域新颖性、引用次数、补造元数据/全文；只覆盖输入材料中的本地响应与快照。
- 示例目录 `examples/minimal/` 明确标注“示例数据（非官方题目材料）”。

## 3. 好效果：本地自检 + 盲验

- 自检：`python tests/selftest.py` 覆盖 32 项断言（含两窗夹具、负向注入、变异、恢复、幂等、包体预检）。
- 盲验：由独立子代理从零复跑并另写 `bohrium/status/BLIND-W4C-litwatch-<日期>.md`，记录复现/未复现/夹具/注入/验不了。
- 公开链接：`GITHUB_URL.txt` 第一行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`（待 lead 同步 `repo-sync/p3/t6-litwatch` 并推送后生效）。
- 提交权只在 lead：本轮包不执行 `playground submit` 或 dry-run 提交。
