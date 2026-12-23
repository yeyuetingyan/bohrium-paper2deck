# trendscan-research-frontier（T4）

面向 `challenge-073af7d3`「研究前沿与趋势分析」的 Skill：从给定材料产出**时间趋势、主题演化、代表性工作、研究空白**四类可检查产物，证据逐字回链，三态标注、冲突与缺失显式记录，统计可复算。

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 主体（适用条件/流程/输出/异常处理/自检/失败模式） |
| `RUNBOOK.md` | 完整调用、输入输出、关键方法、限制、失败处理、资源表 |
| `EVIDENCE-GAIN.md` | 同输入 base vs Skill 对照与原始输出路径 |
| `probe.md` | 官方题面评分维度与交付标准抄录 |
| `SUBMISSION.md` | 好任务/好作品/好效果与公开链接 |
| `scripts/ts_*.py` | prep / compute / check / assemble 与公共原语 |
| `scripts/gain_compare.py` | 可复跑增益对照 |
| `tests/selftest.py` | 31 项自检（3 组夹具 + 11 个反模式/统计注入 + stale checks 拦截 + 变异 + 包体卫生） |
| `examples/minimal/` | 最小调用示例（**example，非正式案例结果**） |
| `evidence-gain/` | 对照原始 JSON |
| `GITHUB_URL.txt` | GitHub 链接（第一行） |

## 快速开始

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'
D:\Python\python.exe -B tests\selftest.py
D:\Python\python.exe -B scripts\gain_compare.py --out-dir evidence-gain
```

详细输入 schema 与命令见 `SKILL.md`、`RUNBOOK.md`；最小输入见 `examples/minimal/README.md`。
