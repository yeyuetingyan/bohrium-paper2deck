# litwatch —— 最新文献发现与追踪

可回放的本地文献增量追踪包：订阅配置 → 时间窗检索 → 上一快照对照 → 新增清单 → 规则提醒 → 投递/抑制/回放。仅处理输入材料中的本地响应与快照，不联网，不声称实时远端覆盖或全域新颖性。

## 快速开始

容器内 Skill 安装在 `/skills/weekly-skill`；官方 Agent 无需先读任何文件，执行一条零参数命令：

```bash
python /skills/weekly-skill/scripts/run_all.py
```

`run_all.py` 默认使用官方布局 `/input`、`/app/work`、`/app/output`（也兼容显式 `--input/--work/--out`），内部依次执行 `lw_prep → lw_scan → lw_check → lw_assemble → lw_replay`；缺 subscription/window/query 时按保守规则自愈并记录到 `uncertainty`/`change_records`；`result.json` 顶层含 `selection_basis`（排序/筛选依据）、`omissions`（遗漏说明）、`window_coverage`（连续窗覆盖，断档时自动拆子窗回溯）；stdout 固定 3 行，失败不抛栈并尽量写出已有产物。排障时仍可单独运行旧的 5 个脚本；自检用 `python /skills/weekly-skill/tests/selftest.py`。

## 文件

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 适用条件、工作流、判定约定、异常处理 |
| `RUNBOOK.md` | 资源表、14 项硬检查、本地复现 |
| `EVIDENCE-GAIN.md` | 本地对照基准与复验命令 |
| `SUBMISSION.md` | 好任务/好作品/好效果自查 |
| `STATUS.md` | 当前版本状态与未验证项 |
| `scripts/` | 纯标准库实现；单入口 `run_all.py` + 旧分步脚本 |
| `examples/minimal/` | **示例数据（非官方题目材料）** |
| `templates/` | 订阅模板、去重键规则表、快照样本（**示例/合成数据**） |
| `tests/selftest.py` | 两窗夹具、case.json-only 入口、output_contract 镜像、负向注入、变异、恢复、幂等、包体预检 |
| `GITHUB_URL.txt` | 公开作品链接第一行（待 lead 同步推送） |

## 关键边界

- 时间窗 `[start,end]` 含边界；`published` 早于窗口但在窗口内入库的记录只进 `newly_indexed`。
- 缺元数据/日期/冲突/失败显式列出，不补造；不声称引用次数或全域新颖性。
- 提交权只在 lead；本包不执行提交或干跑。
