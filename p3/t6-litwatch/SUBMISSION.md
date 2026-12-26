# SUBMISSION（litwatch）

## 1. 好任务：题面要什么，产物就交什么

- 评分表评分维度的每一个名词逐字落成 `result.json.scoring_contract.fields` 的 17 个中文字段；缺字段或篡改值都会被 `lw_check.py` 的 `scoring_contract_fields` 指名失败。
- 任务闭环“订阅配置—按时间窗检索—与上一次快照比对—产出新增清单—按规则提醒”落成 `closed_loop` 六步（含“提醒投递记录”），`closed_loop_complete` 检查标签逐字一致。
- 轨迹：`result.json.trace` 与 `trace.jsonl` 每步映射到产物和 `work:`/`out:` 定位；单元测试包含真实失败→修复→重跑恢复记录（`failure_then_recovery_recorded`）。

## 2. 好作品：可运行、可检查、可回放、边界诚实

- 8 件交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）；官方 Agent 零参数一条命令 `run_all.py` 跑完全流程（自读 `/input`、自愈缺字段并写入 `uncertainty`/`change_records`、自齐必填字段，stdout 固定 3 行，失败容错不抛栈，成功/部分成功 rc=0）。
- `result.json` 根上含 `case_id`、全部 `output_contract` 字段，以及题面要求的 `检索结果`（候选文献/排序筛选结果/元数据/来源定位）、`证据记录`（查询/筛选或追踪依据）、`状态说明`（空结果/冲突/权限或接口异常/不补造文献）；另含 `selection_basis`（每个候选的 relevance_reason/filter_reason/rank/score）、`omissions`（空窗口/无结果/来源未覆盖/权限失败/接口失败）与 `window_coverage`（断档回溯 W1→W2→…，新增带 window_id）。
- 14 项独立硬检查覆盖订阅、窗口连续性、来源可追、元数据、去重、版本链、提醒抑制、快照、回放、缺失/冲突、闭环、评分契约、轨迹。
- 显式不声称：实时远端覆盖、全域新颖性、引用次数、补造元数据/全文；只覆盖输入材料中的本地响应与快照。
- 示例目录 `examples/minimal/` 与模板目录 `templates/`（订阅模板、去重键规则表、快照样本）均明确标注“示例/合成数据（非官方题目材料）”。
- `SKILL.md` 以 `/skills/weekly-skill` 绝对路径给出可执行命令，并先读 `/input/case.json`、`/input/task.md` 与可选 `environment/resources.yaml`；`lw_prep.py` 支持只有 `case.json` 的输入形态；`result.json` 镜像 `output_contract` 声明字段并列出 `contract.unresolved`。

## 与现有订阅提醒服务的边界

现有 RSS、期刊 alert、PubMed/Scholar alert 主要做关键词命中或新条目通知，通常不保留跨窗口的本地快照与已投递键，也不把预印本、正式发表、修订、撤稿/更正合并为同一作品的版本链；重复运行或来源延迟入库时容易重复提醒或误报。本 Skill 的边界与价值：

- **增量状态**：`snapshot_prev → snapshot_next` 与 `delivered_alert_keys` 保证同窗口/同快照重复运行幂等，已投递提醒键不二次推送；
- **版本链合并**：同一作品合并 arXiv 预印本与 DOI 正式版，区分 `preprint_to_published`、`version_update`、`retraction`、`correction`；
- **时间窗诚实性**：延迟入库单列 `newly_indexed`，窗外记录不混入新增，窗口连续性显式记录；
- **可回放证据**：输入哈希、查询式、窗口、去重键、提醒策略、回放命令与 `trace` 全部落盘，可独立复核；
- **轻量可复用**：纯标准库脚本 + `templates/` 模板/规则/快照样本，可直接复用与改写。

同时不声称实时远端覆盖、全域新颖性、引用次数或替代领域专家判断；只处理输入材料中的本地响应与快照。

## 3. 好效果：本地自检 + 盲验

- 自检：`python tests/selftest.py` 覆盖 49 项断言（含 `run_all.py` 零参数官方布局、三输入形态、stdout 3 行、case.json-only、output_contract 镜像、嵌套 window 优先级、selection_basis/omissions、断档回溯 W1→W2→W3、删 omissions 负向注入、两窗夹具、负向注入、变异、恢复、幂等、包体预检）。
- 盲验：由独立子代理从零复跑并另写 `bohrium/status/BLIND-T6-v5-2026-12-26.md`，记录复现/未复现/夹具/注入/验不了。
- 公开链接：`GITHUB_URL.txt` 第一行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`（待 lead 同步 `repo-sync/p3/t6-litwatch` 并推送后生效）。
- 提交权只在 lead：本轮包不执行 `playground submit` 或 dry-run 提交。
