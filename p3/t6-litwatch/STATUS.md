# STATUS（litwatch T6-v4）

- 包路径：`bohrium/p3/t6-litwatch`
- 版本：`1.4-2026-12-26`
- 状态：作者自检通过（待独立盲验与 lead 复核）；**未提交**。
- 本地自检：`tests/selftest.py` rc=0，45 项断言（以最终运行读数为准）。
- 硬检查：14 项（`lw_check.py`），含 17 个逐字中文评分字段、轨迹恢复校验；`output_contract` 镜像由 `selftest.py` 断言与 `contract.unresolved` 诚实列出。
- 包体：**31 文件，总 207,594 B，最大单文件 37,892 B（tests/selftest.py）**；无二进制/`__pycache__`/符号链接。
- 本波改动（T6-v4，单假设：把判断从 Agent 挪进脚本）：
  1. `run_all.py` 零参数默认官方布局 `/input` `/app/work` `/app/output`（仍兼容 `--input/--work/--out` 与环境变量本地测试覆盖）；自读输入目录（case/task/resources/records/subscription*/prior*/snapshot*）；缺 subscription/window/query/dedupe 时按保守规则自愈（window 取输入记录时间跨度、query 取 task.md 主题词/标题、dedupe 用 DOI+arXiv+title_norm 三键），每处默认动作写入 `default_fills` → `uncertainty`/`change_records`；`result.json` 必填字段无条件齐全（含 case_id、全部 output_contract 字段、检索结果/证据记录/状态说明）；stdout 固定 3 行；成功/部分成功 rc=0，只有什么也写不出才非 0；
  2. `SKILL.md` 工作流压成「用法：一句话 + 一条零参数命令」；其余适用条件/判定与字段约定/异常处理/边界原样保留；
  3. 自检 41→45：新增零参数官方布局必填字段、records.jsonl-only（无 subscription）、case.json+prior_snapshot 三输入形态断言与 case 嵌套 window 优先级回归；并适配 stdout 3 行与失败容错断言；盲验后修复 case.json 嵌套 window 被记录跨度覆盖的问题，并记录 window/watermark/lookback 的默认动作。
- 交付：`result.json`、`new_items.json`、`updates.json`、`alerts.json`、`snapshot_next.json`、`report.md`、`replay.md`、`trace.jsonl`（+ `replay_verification.json`）。
- 公开链接：`GITHUB_URL.txt` 已写首行 `https://github.com/yeyuetingyan/bohrium-paper2deck/tree/main/p3/t6-litwatch`；待 lead 用 `repo-sync` 同步推送，当前**未验证远端可访问**。
- 未验证/限制：
  - 无实时远端检索覆盖、无全域新颖性、无引用次数；
  - 平台真实题目材料/官方 DeepSeek Harness 上的表现未验证（本地合成夹具）；
  - 远端 GitHub URL 可达性未验证；
  - 提交/干跑未执行（提交权只在 lead）。
- 下一步：独立子代理盲验（另写 `bohrium/status/BLIND-T6-v4-2026-12-26.md`），lead 复核后决定是否提交第 4 笔。
