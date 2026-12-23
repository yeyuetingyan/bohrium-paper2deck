# annotation-knowledge-pipeline（T5）

面向 `challenge-c050aaed`「阅读批注与知识沉淀」的 Skill：把阅读批注/笔记整理成**有来源落点、可检索、可复用**的知识条目，保留批注类型/颜色/页/段、目录层级、元数据/权限/来源、重复与版本差异、冲突与缺失，并留下可复跑闭环操作记录。

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 主体（适用条件/流程/输入输出/异常处理/自检/失败模式） |
| `RUNBOOK.md` | 完整调用、输入输出、关键方法、限制、失败处理、资源表 |
| `EVIDENCE-GAIN.md` | 同输入 base vs Skill 对照与原始输出路径 |
| `probe.md` | 官方题面评分维度与交付标准抄录 |
| `SUBMISSION.md` | 好任务/好作品/好效果与公开链接 |
| `scripts/an_*.py` | prep / build / check / assemble / search / replay 与公共原语 |
| `scripts/gain_compare.py` | 可复跑增益对照 |
| `tests/selftest.py` | 23 项自检（4 个夹具实例/3 类场景 + 注入 + 变异 + 复跑篡改 + 包体卫生） |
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
