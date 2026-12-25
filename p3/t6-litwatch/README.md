# litwatch —— 最新文献发现与追踪

可回放的本地文献增量追踪包：订阅配置 → 时间窗检索 → 上一快照对照 → 新增清单 → 规则提醒 → 投递/抑制/回放。仅处理输入材料中的本地响应与快照，不联网，不声称实时远端覆盖或全域新颖性。

## 快速开始

容器内 Skill 安装在 `/skills/weekly-skill`（先读 `/input/case.json` 与 `/input/task.md`，有 `environment/resources.yaml` 一并读取）：

```bash
SK=/skills/weekly-skill
python $SK/scripts/lw_prep.py --input /input --work /app/work
python $SK/scripts/lw_scan.py --work /app/work
python $SK/scripts/lw_check.py --work /app/work
python $SK/scripts/lw_assemble.py --input /input --work /app/work --out /app/output
python $SK/scripts/lw_replay.py --input /input --work /app/work --out /app/output
python $SK/tests/selftest.py
```

`subscription.json` 不是必需输入：`lw_prep.py` 支持只有 `case.json` 的形态，可按题面补全 `work/subscription.json` 后继续。

## 文件

| 路径 | 说明 |
|---|---|
| `SKILL.md` | 适用条件、工作流、判定约定、异常处理 |
| `RUNBOOK.md` | 资源表、14 项硬检查、本地复现 |
| `EVIDENCE-GAIN.md` | 本地对照基准与复验命令 |
| `SUBMISSION.md` | 好任务/好作品/好效果自查 |
| `STATUS.md` | 当前版本状态与未验证项 |
| `scripts/` | 纯标准库实现 |
| `examples/minimal/` | **示例数据（非官方题目材料）** |
| `templates/` | 订阅模板、去重键规则表、快照样本（**示例/合成数据**） |
| `tests/selftest.py` | 两窗夹具、case.json-only 入口、output_contract 镜像、负向注入、变异、恢复、幂等、包体预检 |
| `GITHUB_URL.txt` | 公开作品链接第一行（待 lead 同步推送） |

## 关键边界

- 时间窗 `[start,end]` 含边界；`published` 早于窗口但在窗口内入库的记录只进 `newly_indexed`。
- 缺元数据/日期/冲突/失败显式列出，不补造；不声称引用次数或全域新颖性。
- 提交权只在 lead；本包不执行提交或干跑。
